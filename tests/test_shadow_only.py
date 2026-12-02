"""SHADOW ONLY mode (config.json np_shadow_only, the owner's setting; bot.py Night.np_shadow_only_go) and the BOOK RESET
(python3 memebot/bot.py reset --data DIR --balance 100 [--dry-run]; bot.reset_book).

SHADOW ONLY: every New Pairs entry the bot would book (a SNIPE's first reading, a momentum fire), after every check that
entry makes, is followed as a SHADOW instead: the real order's size, the shadows' curve fill with every cost, the same
exits, learned at shadow_weight into the memory that mode's real trade would teach; never a trade, never a move of the
balance. RISK's limits that guard the booked balance never stop it, its session and job windows do; the cap is
shadow_only_max_open within the poller's one call; a restart keeps the book and the counts; the page's badge says
"paper · shadow only". RESET: refused while positions are open, the originals archived byte for byte first (numbered,
never overwritten), the night at 0 %, one LOGGER line, everything else untouched, a dry run writes nothing.

Offline, on tests/test_newpairs_engine.py's FakeFeeds and CurveMarket (pump.fun's maths as Jupiter, SOL at $100) and the
harnesses of tests/test_shadow.py and tests/test_snipe.py. Paper on paper: these tests say the code does what it says,
never that a shadow's P&L would have been earned."""

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import test_newpairs_engine as E
import test_shadow as S
import test_snipe as SN

os.environ["MEMEBOT_LIVE"] = "0"
os.environ["MEMEBOT_FEEDS"] = "0"
mb = E.mb
lr = mb.learner
CONFIG = mb.load_config()                       # today's config.json on the code's defaults
MODE_NOW = "paper · shadow only" if CONFIG.get("np_shadow_only") is True else "paper"   # the owner's switch today
ONLY = "SHADOW ONLY: followed, not bought (owner's setting)"
SHADOWED = "shadowed: followed, not bought"     # the watch list's status of a followed coin (never "rejected")


def counts(followed=0, not_followed=0, cap=0, dropped=0, risk_would=0):
    """night["shadow_only"] as the bot keeps it (bot.SHADOW_ONLY_KEYS)."""
    return {"followed": followed, "not_followed": not_followed, "cap": cap, "dropped": dropped,
            "risk_would": risk_would}


def snipe_cfg(**kw):
    """tests/test_snipe.py's SNIPE settings (config.json's), in SHADOW ONLY mode."""
    c = SN.cfg(np_shadow_only=True)
    c.update(kw)
    return c


def momentum_cfg(**kw):
    """tests/test_shadow.py's momentum settings, in SHADOW ONLY mode."""
    c = S.cfg(np_shadow_only=True)
    c.update(kw)
    return c


class Base(SN.Base):
    def only_lines(self, n, mint=None):
        sym = mint.upper() if mint else None
        return [r["text"] for r in n.state["night"]["decisions"]
                if r["agent"] == "EXECUTOR" and r["action"] == "shadow" and (sym is None or r["coin"] == sym)]

    def untouched(self, n, balance=100.0):
        """Nothing was booked: no trade, no position, the balance as it was, no ENTER line, no loss streak."""
        night = n.state["night"]
        self.assertEqual((n.state["positions"], night["trades"], night["streak"], n.state["balance"]),
                         ({}, [], 0, balance))
        self.assertEqual(self.lines(n, "EXECUTOR", "enter"), [])


class Snipe(Base):
    def test_a_snipe_fire_is_followed_at_the_real_orders_size_and_never_booked(self):
        real = self.night(SN.cfg())                                 # the same coin, the book as it trades today
        self.first(real, "zap", 3.0)                                # (the snipers' 2.7 SOL in its first second)
        rpos = real.state["positions"]["zap"]
        self.setUp()
        n = self.night(snipe_cfg())
        coin = self.first(n, "zap", 3.0)
        self.untouched(n)
        sh = n.shadows["zap"]
        self.assertEqual((sh["shadow"], sh["shadow_why"], sh["snipe"], sh["stop_pct"], sh["fill"], sh["strategy"]),
                         ("only", "shadow only: the owner's setting", True, -10.0, "curve", "new_pairs"))
        self.assertEqual((sh["cost"], sh["size_pct"]), (rpos["cost"], rpos["size_pct"]))      # $10: 10 % of $100
        self.assertEqual(sh["cost"], 10.0)
        self.assertLessEqual(abs(sh["raw"] - rpos["raw"]) / rpos["raw"], 1e-6)   # the curve maths: Jupiter's to the unit
        self.assertEqual([q for q in self.m.quotes if "zap" in q], [])          # never a Jupiter quote for it
        self.assertEqual(coin.status, SHADOWED)
        self.assertEqual(n.np_shadow_wl.get("zap").status, "entered")           # its own copy, entered there
        self.assertEqual(self.only_lines(n, "zap"), [ONLY + " · 10% of $100.00 = $10.00"])
        self.assertEqual((n.state["night"]["checked"], n.state["night"]["last_rug"]), (1, {"coin": "ZAP", "pass": True}))
        self.assertEqual(n.np_snipe_rugs, {"zap": coin.t0})                     # RugCheck for the tape, as any snipe
        self.assertEqual(n.state["night"]["shadow_only"], counts(1))
        # the snipe's own exits: its -10 % stop, not the momentum's -7
        self.to_gain(n, "zap", -8.0)
        self.assertIn("zap", n.shadows)
        before = copy.deepcopy(n.mem_snipe["labels"])
        self.to_gain(n, "zap", -11.0)
        self.assertEqual(n.shadows, {})
        row = n.state["shadow"]["closed"][-1]
        self.assertEqual((row["kind"], row["exit"], row["weight"]), ("only", "stop -11%", 0.5))
        # learned at shadow_weight, into the snipes' memory (memory_snipe.json), never memory.json
        self.assertEqual((n.mem_snipe["shadows"], n.mem_snipe["samples"], n.mem.get("shadows")), (1, 0, None))
        for lab in sh["learn"]:
            self.assertAlmostEqual(n.mem_snipe["labels"][lab]["n"], (before.get(lab) or {}).get("n", 0) + 0.5)
            self.assertAlmostEqual(n.mem_snipe["labels"][lab]["sum"],
                                   (before.get(lab) or {}).get("sum", 0) + 0.5 * row["pnl_pct"], places=3)
        self.assertEqual(lr.load(n.mem_snipe_path)["shadows"], 1)
        self.assertEqual(n.state["shadow"]["by"]["only"]["n"], 1)
        self.untouched(n)
        self.assertEqual(self.only_lines(n, "zap"), [ONLY + " · 10% of $100.00 = $10.00"])     # once a coin
        stats = n.panel_doc()["shadow_stats"]
        self.assertEqual((stats["only"]["n"], stats["learner"]["n"], stats["risk"]["n"]), (1, 0, 0))
        self.assertEqual(stats["shadow_only"], counts(1))

    def test_the_tape_says_it_and_has_no_live_trade(self):
        n = self.night(snipe_cfg())
        self.assertIsNotNone(n.rec)
        self.first(n, "tp", 3.0)
        self.to_gain(n, "tp", -11.0)
        self.assertTrue(n.rec.drain(5.0))
        rows = [x for _, p in mb.recorder.tape_files(os.path.join(self.dir, "tapes")) for x in mb.recorder.read_lines(p)]
        mine = [x for x in rows if x.get("m") == "tp"]
        self.assertEqual([(x["d"], x["why"]) for x in mine if x["k"] == "dec"][0],
                         ("shadow only", "followed, not bought (owner's setting)"))
        sh = [x for x in mine if x["k"] == "shadow"]
        self.assertEqual([x["act"] for x in sh], ["open", "sell"])
        self.assertEqual((sh[0]["kind"], sh[0]["entry"], sh[0]["snipe"], sh[0]["stop_pct"], sh[0]["size_pct"],
                          sh[0]["usd"]), ("only", "snipe", True, -10.0, 10.0, 10.0))
        self.assertFalse([x for x in mine if x["k"] in ("buy", "sell")])    # never a live trade's line
        start = [x for x in rows if x["k"] == "start"][0]
        self.assertEqual((start["cfg"]["np_shadow_only"], start["cfg"]["shadow_only_max_open"]), (True, 40))
        R = SN.mb_replay()
        tape = R.read_tape(self.dir)
        self.assertEqual((tape.summary()["unknown_kinds"], tape.live_trades()), ({}, []))
        self.assertIsNone(R.live_check(tape, dict(CONFIG)))             # nothing booked: nothing to check

    def test_a_snipe_a_real_one_would_not_take_is_not_followed_either(self):
        n = self.night(snipe_cfg())
        late = self.first(n, "late", 0.8, after=11.0)                   # its first reading too late after the create
        self.assertEqual(late.status, "rejected: snipe: first reading 11.0 s after the create (max 10 s)")
        heavy = self.first(n, "heavy", 60.8, dev_sol=60.0)               # the creator bought 71.5 %
        self.assertEqual(heavy.status, "rejected: dev bought 71.5% (max 70%)")
        self.assertEqual(n.shadows, {})
        self.assertEqual(self.only_lines(n), [])
        self.assertNotIn("shadow_only", n.state["night"])                # nothing it would have booked: nothing counted
        # a curve fill takes a fresh reading only (np_snipe_late, as a real curve fill): an older one is dropped, counted
        # (a real snipe with nothing held would have asked Jupiter, which prices the chain now)
        self.turn(n, E.create("old", "OLD"), sec=0.5)
        self.clock.advance(3.0)
        n.now = self.clock.now()
        self.feeds.push(dict(E.reading("old", 0.8, 9000), t=self.clock.epoch() - 2.0))   # read 2 s before the bot sees it
        n.np_events(0.25, 400)
        self.assertTrue(n.wl.get("old").status.startswith("rejected: snipe not bought: its reading is 2.0 s old"))
        self.assertNotIn("old", n.shadows)
        self.assertEqual(n.state["night"]["shadow_only"], counts(0, 1))
        self.untouched(n)


class Momentum(Base):
    def test_a_momentum_fire_is_followed_at_the_real_orders_size_and_never_booked(self):
        real = self.night(S.cfg())                                      # the same coin and readings, bought for real
        self.launch(real, "aaa")
        rpos = copy.deepcopy(real.state["positions"]["aaa"])
        flags = self.lines(real, "SCANNER", "flag")
        self.read(real, "aaa", self.rsol(rpos, 7.3))
        rtrade = real.state["night"]["trades"][-1]
        self.setUp()
        n = self.night(momentum_cfg())
        self.launch(n, "aaa")
        self.untouched(n)
        sh = n.shadows["aaa"]
        self.assertEqual((sh["shadow"], sh["fill"], sh["plan"]["tier"], sh.get("snipe"), sh.get("stop_pct")),
                         ("only", "curve", "scalp", None, None))
        self.assertEqual((sh["cost"], sh["size_pct"], sh["holders"]), (rpos["cost"], rpos["size_pct"], rpos["holders"]))
        self.assertAlmostEqual(sh["tokens_ui"], rpos["tokens_ui"], delta=1e-3)
        self.assertEqual(self.m.quotes, [])                             # no quote, no sell simulation: a shadow's fill
        self.assertIn("aaa", self.m.rug_calls)                          # RugCheck judged it, as the real entry
        self.assertTrue(self.lines(n, "RUG CHECK", "pass"))
        self.assertEqual(n.wl.get("aaa").status, SHADOWED)
        self.assertEqual(self.only_lines(n, "aaa"), [ONLY + " · 10% of $100.00 = $10.00"])
        self.assertEqual(self.lines(n, "SCANNER", "flag"), flags)
        before = copy.deepcopy(n.mem["labels"])
        self.read(n, "aaa", self.rsol(sh, 7.3))                         # the scalp's +7 %: sold, as the real one
        self.assertEqual(n.shadows, {})
        row = n.state["shadow"]["closed"][-1]
        self.assertEqual((row["kind"], row["exit"], row["weight"]), ("only", "TP +7%", 0.5))
        self.assertEqual(rtrade["why"], "TP +7%")
        self.assertAlmostEqual(row["pnl_pct"], rtrade["pnl_pct"], delta=0.11)
        # learned at shadow_weight into memory.json (a momentum trade's memory), never the snipes'
        self.assertEqual((n.mem["shadows"], n.mem["samples"], n.mem_snipe.get("shadows")), (1, 0, None))
        for lab in sh["learn"]:
            self.assertAlmostEqual(n.mem["labels"][lab]["n"], (before.get(lab) or {}).get("n", 0) + 0.5)
        self.untouched(n)

    def test_the_learner_still_skips_and_its_explore_is_followed_at_half_size(self):
        n = self.night(momentum_cfg(learn_explore_every=5))
        self.skip_tg(n)
        for i in range(5):
            self.launch(n, "c%d" % i)
        self.assertEqual([n.shadows["c%d" % i]["shadow"] for i in range(5)], ["learner"] * 4 + ["only"])
        self.assertEqual(n.shadows["c4"]["cost"], 5.0)                  # the explore's half size: 10 % x0.5 of $100
        self.assertEqual((n.mem["skipped"], n.mem["explored"]), (4, 1))   # the explore committed, as its buy would be
        self.assertEqual(self.only_lines(n, "c4"), [ONLY + " · 10% of $100.00 x0.50 LEARNER = $5.00"])
        self.untouched(n)

    def test_a_held_position_from_before_the_switch_keeps_its_exits(self):
        n = self.night(S.cfg())
        self.launch(n, "old")                                           # bought for real before the switch
        pos = n.state["positions"]["old"]
        bal = n.state["balance"]
        n.cfg["np_shadow_only"] = True                                  # the owner switches it on
        self.launch(n, "new", social=(True, False, False))
        self.assertEqual((sorted(n.state["positions"]), n.shadows["new"]["shadow"]), (["old"], "only"))
        self.assertEqual(n.state["balance"], bal)
        self.read(n, "old", self.rsol(pos, -9))                         # its stop sells it, for real
        self.assertEqual((n.state["positions"], len(n.state["night"]["trades"])), ({}, 1))
        self.assertIn("new", n.shadows)


class Risk(Base):
    def test_the_booked_balances_limits_never_stop_it_and_the_session_and_job_windows_do(self):
        n = self.night(snipe_cfg(max_trades_per_night=2, max_open=0))
        night = n.state["night"]
        night["trades"] = [{"pnl": -1.0}, {"pnl": -2.0}]               # 2 trades tonight (max), 0 open allowed
        night["cooldown_until"] = n.epoch() + 600                       # the pause after a losing streak
        night["start_equity"] = 200.0                                   # the night at -50 %: stopped for the night
        self.assertIsNotNone(n.why_no_entries(400, {}))
        self.assertIsNone(n.why_no_entries(400, {}, book=False))
        self.assertEqual(self.first(n, "a", 0.8).status, SHADOWED)
        night["start_equity"] = 140.0                                   # -28.6 %: the dump guard's
        self.first(n, "b", 0.8)
        n.state["balance"] = 45.0                                       # under a $50 book: the SIZER buys nothing
        night["start_equity"] = 45.0
        self.first(n, "c", 0.8)
        self.assertEqual(sorted(n.shadows), ["a", "b", "c"])
        self.assertEqual((n.shadows["a"]["cost"], n.shadows["c"]["cost"]), (10.0, 5.0))   # the SIZER's floor: $5
        self.assertEqual(self.only_lines(n, "c"), [ONLY + " · 10% of $45.00 = $4.50, raised to the $5.00 minimum: $5.00"
                                                   " · RISK would not have booked it: 0 positions open (max)"])
        self.assertEqual({k: p["risk_would"] for k, p in n.shadows.items()}, dict.fromkeys("abc", "0 positions open (max)"))
        self.assertEqual(self.lines(n, "RISK", "skip"), [])                 # RISK said no "no entry"
        self.assertEqual(self.lines(n, "SIZER", "skip"), [])
        # the session's last minutes and a job's: nothing is bought there, so nothing is followed
        d = self.first(n, "d", 0.8, left=10)
        self.assertEqual(d.status, "rejected: snipe not bought: last 10 min: no new entries")
        n.job_left = 4.0
        e = self.first(n, "e", 0.8)
        self.assertTrue(e.status.startswith("rejected: snipe not bought: last 5 min of this job"), e.status)
        n.job_left = None
        self.assertEqual(sorted(n.shadows), ["a", "b", "c"])
        self.assertEqual((n.state["positions"], n.state["balance"], night["trades"]),
                         ({}, 45.0, [{"pnl": -1.0}, {"pnl": -2.0}]))

    def test_a_momentum_fire_past_the_night_stop_and_a_full_book_is_followed(self):
        n = self.night(momentum_cfg(max_open=0))
        n.state["night"]["start_equity"] = 200.0
        self.launch(n, "aaa")
        self.assertEqual(n.shadows["aaa"]["shadow"], "only")
        self.assertFalse([t for t in self.lines(n, "RISK") if t.startswith("no entry")])
        self.untouched(n)

    def test_the_rules_about_the_coin_keep_applying(self):
        bad = E.rug_report("bad", risks=[{"name": "Creator history of rugged tokens", "level": "warn"}])
        n = self.night(momentum_cfg())
        self.launch(n, "bad", report=bad)
        self.read(n, "bad", 4.8)
        self.assertTrue(n.wl.get("bad").status.startswith("rejected: risk: Creator history"))
        self.assertEqual(n.shadows, {})
        self.assertEqual(self.only_lines(n), [])
        self.untouched(n)


class Cap(Base):
    def test_a_coin_over_the_cap_is_counted_and_said_never_silently_lost(self):
        n = self.night(snipe_cfg(shadow_only_max_open=2))
        for m in ("a", "b", "c"):
            self.first(n, m, 3.0)
        self.assertEqual(sorted(n.shadows), ["a", "b"])
        self.assertEqual(n.wl.get("c").status, "rejected: shadow only: not followed: 2 shadows open (max 2)")
        self.assertEqual(self.only_lines(n, "c"), ["SHADOW ONLY C not followed: 2 shadows open (max 2) · not bought "
                                                   "either (owner's setting) · 1 not followed tonight (1 by the cap)"])
        self.assertEqual(n.state["night"]["shadow_only"], counts(2, 1, 1))
        self.assertEqual(n.panel_doc()["shadow_stats"]["shadow_only"], counts(2, 1, 1))
        self.first(n, "d", 0.8)
        self.assertEqual(n.state["night"]["shadow_only"], counts(2, 2, 2))
        self.assertEqual(len(self.only_lines(n, "d")), 1)
        self.to_gain(n, "a", -11.0)                                     # one closes: room for the next coin
        self.first(n, "e", 0.8)
        self.assertEqual(sorted(n.shadows), ["b", "e"])
        self.untouched(n)

    def test_the_cap_is_raised_only_within_the_pollers_one_call(self):
        n = self.night(snipe_cfg())
        self.assertEqual(n.np_shadow_cap(), 40)                         # shadow_only_max_open
        for kw, want in (({"np_shadow_only": False}, 20),              # shadow_max_open, as before
                         ({"shadow_only_max_open": 80}, 60),           # 100 keys a call less the 40 watched
                         ({"rec_max_keys": 60}, 20), ({"np_max_watch": 90}, 10), ({"rec_max_keys": 30}, 0),
                         ({"shadow_only_max_open": "x"}, 40), ({"shadow_only_max_open": None}, 40),
                         ({"shadow_only_max_open": float("nan")}, 40), ({"shadow_only_max_open": -5}, 0),
                         ({"shadow_only_max_open": 1e300}, 60)):
            with self.subTest(kw=kw):
                c = snipe_cfg()
                c.update(kw)
                with unittest.mock.patch.object(n, "cfg", c):
                    self.assertEqual(n.np_shadow_cap(), want)
        self.assertEqual(mb.DEFAULTS["shadow_only_max_open"], 40)
        # the learner's and RISK's shadows count in the same cap (one poll call holds them all), but an entry the
        # bot would make comes first: the skipped coin's shadow makes room for it
        m = self.night(momentum_cfg(shadow_only_max_open=1), folder=tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, m.dir, True)
        self.skip_tg(m)
        self.launch(m, "sss")                                           # Telegram: the LEARNER skips it, a shadow
        self.assertEqual({k: p["shadow"] for k, p in m.shadows.items()}, {"sss": "learner"})
        self.launch(m, "xxx", social=(True, False, False))              # X: an entry, at the cap
        self.assertEqual({k: p["shadow"] for k, p in m.shadows.items()}, {"xxx": "only"})
        self.assertEqual(m.state["night"]["shadow_only"], counts(1))
        self.assertIn("SHADOW SSS dropped: room for an entry the bot would make (shadow only, 1 shadows open (max 1)) "
                      "· not learned", self.lines(m, "LEARNER", "shadow"))

    def test_the_poll_rate_follows_the_shadow_only_book(self):
        n = self.night(snipe_cfg())
        self.first(n, "a", 3.0)
        self.assertEqual(self.feeds.holding[-1], True)                  # as the book holding it would: 0.5 s
        self.to_gain(n, "a", -11.0)
        self.assertEqual((n.shadows, self.feeds.holding[-1]), ({}, False))


class Review(Base):
    """The review of the SHADOW ONLY change (scratchpad review/p1, p2, p4, p5, p6, p10): each finding, fixed."""

    def test_shadow_on_false_still_follows_every_entry(self):
        """p1: shadow_on is the LEARNER's and RISK's shadows' switch; SHADOW ONLY follows with it off (np_shadow_open
        checks the kind), and the LEARNER's skip is no shadow then."""
        n = self.night(snipe_cfg(shadow_on=False))
        self.first(n, "zap", 3.0)
        self.assertEqual((n.shadows["zap"]["shadow"], n.state["night"]["shadow_only"]), ("only", counts(1)))
        m = self.night(momentum_cfg(shadow_on=False), folder=tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, m.dir, True)
        self.skip_tg(m)
        self.launch(m, "sss")                                           # Telegram: the LEARNER skips it: no shadow
        self.launch(m, "run", E.RUNNER, social=(True, False, False))
        self.assertEqual({k: p["shadow"] for k, p in m.shadows.items()}, {"run": "only"})
        self.assertFalse([t for t in self.only_lines(m) if "no price" in t])
        self.untouched(m)

    def test_a_momentum_entry_at_the_cap_waits_and_is_followed_when_room_comes(self):
        """p4: an entry refused by the cap with no LEARNER or RISK shadow to drop: a momentum coin waits (retried, as a
        RISK block is), counted once by the cap, and is followed on a later fire once a shadow closes."""
        n = self.night(momentum_cfg(shadow_only_max_open=1))
        self.launch(n, "aaa", social=(True, False, False))
        self.launch(n, "bbb", social=(True, False, False))
        self.assertEqual(list(n.shadows), ["aaa"])
        bbb = n.wl.get("bbb")
        self.assertEqual(bbb.status, "watching")                        # not rejected: it waits
        self.assertEqual(n.state["night"]["shadow_only"], counts(1, cap=1))
        self.assertEqual(len(self.only_lines(n, "bbb")), 1)             # said once, however often it fires
        self.to_gain(n, "aaa", -8.0)                                    # the momentum stop: room
        self.assertEqual(n.shadows, {})
        for rsol in (4.8, 5.3, 5.8, 6.3):
            self.read(n, "bbb", rsol)
            if "bbb" in n.shadows:
                break
        self.assertEqual((n.shadows["bbb"]["shadow"], n.wl.get("bbb").status), ("only", SHADOWED))
        self.assertEqual(n.state["night"]["shadow_only"], counts(2, cap=1))
        self.untouched(n)

    def test_the_book_rules_verdict_rides_on_every_followed_entry(self):
        """p6: SHADOW ONLY follows every entry (12 snipes), but marks the ones the book would not have made (max_open 8:
        the 9th to 12th), on the shadow, its tape line and the counts; the "only_book" stats are the rest."""
        n = self.night(snipe_cfg())
        for i in range(12):
            self.first(n, "s%02d" % i, 3.0)
        would = {k: p["risk_would"] for k, p in n.shadows.items()}
        self.assertEqual(sorted(k for k, v in would.items() if v is None), ["s%02d" % i for i in range(8)])
        self.assertEqual({would["s%02d" % i] for i in range(8, 12)}, {"8 positions open (max)"})
        self.assertEqual(n.state["night"]["shadow_only"], counts(12, risk_would=4))
        self.assertIn("RISK would not have booked it: 8 positions open (max)", self.only_lines(n, "s11")[0])
        self.to_gain(n, "s00", -11.0)                                   # one of the book's closes at its stop
        self.to_gain(n, "s11", -11.0)                                   # and one outside it
        stats = n.panel_doc()["shadow_stats"]
        self.assertEqual((stats["only"]["n"], stats["only_book"]["n"]), (2, 1))
        vb = n.state["night"]["only_book"]
        self.assertEqual((vb["closed"], vb["streak"]), (1, 1))
        self.assertLess(vb["pnl"], 0)
        self.first(n, "s12", 3.0)                                       # a place in the book again
        self.assertIsNone(n.shadows["s12"]["risk_would"])
        rows = {r["symbol"]: r for r in n.panel_doc()["shadows"] if r["status"] == "open"}
        self.assertEqual(rows["S10"]["risk_would"], "8 positions open (max)")
        self.assertTrue(n.rec.drain(5.0))
        lines = [x for _, p in mb.recorder.tape_files(os.path.join(self.dir, "tapes")) for x in mb.recorder.read_lines(p)]
        opens = {x["m"]: x.get("risk_would") for x in lines if x.get("k") == "shadow" and x.get("act") == "open"}
        self.assertEqual((opens["s03"], opens["s09"]), (None, "8 positions open (max)"))
        self.untouched(n)

    def test_a_followed_coin_is_shadowed_never_rejected_on_the_page_or_the_tape(self):
        """p2: the watch row says "shadowed" (the page's own class, amber), and the tape has the "shadow only"
        decision alone, no "reject" beside it; the EXECUTOR sheet shows the shadow book."""
        n = self.night(snipe_cfg())
        self.first(n, "tp", 3.0)
        rows = {r["symbol"]: r for r in n.panel_doc()["watch"]}
        self.assertEqual(rows["TP"]["status"], SHADOWED)
        self.to_gain(n, "tp", -11.0)
        n.rec.tick()
        self.assertTrue(n.rec.drain(5.0))
        lines = [x for _, p in mb.recorder.tape_files(os.path.join(self.dir, "tapes")) for x in mb.recorder.read_lines(p)]
        self.assertEqual([(x["d"], x["why"]) for x in lines if x.get("m") == "tp" and x["k"] == "dec"],
                         [("shadow only", "followed, not bought (owner's setting)")])
        with open(mb.PAGE, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn('/^shadow/.test(k) ? "sh"', page)
        self.assertLess(page.index('/^shadow/.test(k) ? "sh"'), page.index('/^(reject|skip|filter|fail|drop)/.test(k)'))
        self.assertIn(".stc.sh {", page)
        self.assertIn("function shadowBlock()", page)
        self.assertIn("out.push(shadowBlock());", page)
        for key in ("D.shadows", "ss.only_book", "so.risk_would", "x.risk_would"):
            self.assertIn(key, page)

    def test_the_report_and_the_nights_history_say_a_shadow_only_night(self):
        """p10: the morning report says the mode and what it followed; nights[] keeps the night's SHADOW ONLY counts and
        result; the "only" shadows dropped without a result are counted; the mode line is said each night."""
        n = self.night(snipe_cfg(shadow_only_max_open=1))
        self.first(n, "a", 3.0)
        self.first(n, "b", 3.0)                                         # over the cap: a snipe is not followed
        self.to_gain(n, "a", -11.0)                                     # a closes at its stop
        self.first(n, "c", 3.0)
        n.np_shadow_drop("c", "test")                                   # ended without a result
        rep = mb.report_text(n.state)
        self.assertIn("Režim LEN TIENE (voľba majiteľa): bot nič nekúpil, každý vstup sledoval ako tieňový obchod · "
                      "sledovaných 2, nesledovaných 1, odmietnutých limitom 1, bez výsledku 1, RISK by nepustil 0 · "
                      "uzavretých 1, v zisku 0, priemer ", rep)
        self.assertIn("v režime LEN TIENE každý vstup bota", rep)
        n.close_night()
        row = n.state["nights"][-1]
        self.assertEqual({k: row["shadow_only"][k] for k in ("followed", "not_followed", "cap", "dropped", "n", "wins")},
                         {"followed": 2, "not_followed": 1, "cap": 1, "dropped": 1, "n": 1, "wins": 0})
        self.assertLess(row["shadow_only"]["mean_pnl_pct"], -10)
        n.begin("2026-11-26")                                           # 24/7: the next day says the mode again
        said = [t for t in self.lines(n, "RISK", "shadow") if t.startswith("SHADOW ONLY (the owner's setting")]
        self.assertEqual(len(said), 1)
        self.assertNotIn("shadow_only", mb.night_row({"id": "x", "start_equity": 100.0, "trades": []}, 100.0))
        self.assertEqual(mb.night_row({"id": "x", "start_equity": 100.0, "trades": [{"pnl": "junk"}, 5]}, 90.0)["pnl"],
                         -10.0)

    def test_the_shadows_switched_off_by_an_error_count_the_dropped_ones(self):
        n = self.night(snipe_cfg())
        self.first(n, "a", 3.0)
        with unittest.mock.patch.object(n, "np_shadow_rows", side_effect=RuntimeError("boom")):
            n.np_shadow_safe("np_shadow_rows")
        self.assertEqual((n.shadows, n.state["night"]["shadow_only"]), ({}, counts(1, dropped=1)))


class Migrated(unittest.TestCase):
    def test_the_migrated_scanner_books_nothing_under_the_switch(self):
        """p5: with the migrated strategy on beside (or instead of) New Pairs, SHADOW ONLY books nothing there either
        (it has no shadows: it buys and follows nothing), said once a run; the switch off: it buys as before."""
        import test_memebot as TM
        for strategies in (["new_pairs", "migrated"], ["migrated"]):
            with self.subTest(strategies=strategies):
                t = TM.Night("test_a_stop_loss_and_the_loss_streak_pause")
                t.setUp()
                self.addCleanup(t.tearDown)
                t.cfg = TM.cfg(strategies=strategies, np_shadow_only=True)
                t.coin("aaa")
                n = t.night(TM.T0)
                bal = n.state["balance"]
                n.tick(400)
                n.tick(400)
                self.assertEqual((n.state["positions"], n.state["balance"]), ({}, bal))
                said = [d["text"] for d in n.state["night"]["decisions"] if d["agent"] == "RISK"
                        and d["text"].startswith("SHADOW ONLY (the owner's setting, np_shadow_only): the migrated")]
                self.assertEqual(len(said), 1)
                self.assertEqual(n.panel_doc()["mode"], "paper · shadow only")
        t = TM.Night("test_a_stop_loss_and_the_loss_streak_pause")
        t.setUp()
        self.addCleanup(t.tearDown)
        t.cfg = TM.cfg(strategies=["migrated"], np_shadow_only=False)
        t.coin("aaa")
        n = t.night(TM.T0)
        n.tick(400)
        self.assertEqual(list(n.state["positions"]), ["aaa"])


class Restart(Base):
    def test_a_restart_keeps_the_book_and_the_counts_and_follows_again(self):
        n = self.night(snipe_cfg())
        self.first(n, "a", 3.0)
        self.to_gain(n, "a", -11.0)                                     # one closed
        self.first(n, "b", 0.8)                                         # one open
        n.save()
        st = mb.read_json(os.path.join(self.dir, "state.json"), {})
        self.assertEqual((st["shadow"]["open"], st["shadow"]["by"]["only"]["n"], st["balance"]), (["B"], 1, 100.0))
        n2 = self.night(snipe_cfg())
        self.assertEqual(n2.shadows, {})
        self.assertIn("SHADOW 1 open shadow trade dropped by the restart, not learned: B", self.lines(n2, "LEARNER"))
        self.assertEqual((n2.state["shadow"]["by"]["only"]["n"], n2.state["night"]["shadow_only"]),
                         (1, counts(2, dropped=1)))                    # B: dropped by the restart, counted
        self.assertEqual(n2.mem_snipe["shadows"], 1)                    # memory_snipe.json kept its lesson
        self.first(n2, "c", 0.8)                                        # and it follows again
        self.assertEqual(n2.shadows["c"]["shadow"], "only")
        self.assertEqual(n2.state["night"]["shadow_only"]["followed"], 3)
        said = [t for t in self.lines(n2, "RISK", "shadow") if t.startswith("SHADOW ONLY (the owner's setting")]
        self.assertEqual(len(said), 2)                                  # once a run: n's and n2's
        self.untouched(n2)

    def test_an_older_or_broken_record_loads(self):
        old = {"n": 3, "wins": 1, "sum": -9.0, "by": {"learner": {"n": 2, "wins": 1, "sum": -4.0},
                                                       "risk": {"n": 1, "wins": 0, "sum": -5.0}}, "closed": [], "open": []}
        self.assertEqual(mb.shadow_book(old)["by"]["only"], {"n": 0, "wins": 0, "sum": 0.0})
        for junk in (None, "x", [], {"followed": "x", "not_followed": float("inf"), "cap": -3}, {"followed": True}):
            with self.subTest(junk=repr(junk)[:40]):
                got = mb.shadow_only_count(junk)
                self.assertEqual(set(got), set(counts()))
                self.assertTrue(all(isinstance(v, int) and v >= 0 for v in got.values()))
        with open(os.path.join(self.dir, "state.json"), "w") as fh:
            json.dump({"balance": 100.0, "positions": {}, "shadow": old}, fh)
        n = self.night(snipe_cfg())
        n.state["night"]["shadow_only"] = "junk"                        # a hand-edited night
        self.assertEqual(n.panel_doc()["shadow_stats"]["shadow_only"], counts())
        json.dumps(n.panel_doc(), allow_nan=False)
        self.first(n, "a", 0.8)
        self.assertEqual(n.state["night"]["shadow_only"]["followed"], 1)


class Page(unittest.TestCase):
    def panel(self, c):
        return mb.panel({"balance": 100.0, "positions": {}}, c, {}, None)

    def test_the_panel_says_the_mode(self):
        self.assertEqual(self.panel(CONFIG)["mode"], MODE_NOW)                          # config.json: the owner's
        for v, want in ((False, "paper"), (True, "paper · shadow only"), (1, "paper · shadow only"), (0, "paper"),
                        ("yes", "paper"), (None, "paper"), ([1], "paper"), (float("nan"), "paper")):
            with self.subTest(v=v):
                self.assertEqual(self.panel(dict(CONFIG, np_shadow_only=v))["mode"], want)
        # the switch is the whole book's: the migrated scanner books nothing under it either (Migrated below)
        self.assertEqual(self.panel(dict(CONFIG, strategies=["migrated"], np_shadow_only=True))["mode"],
                         "paper · shadow only")
        self.assertEqual(self.panel(dict(CONFIG, strategies=["migrated"], np_shadow_only=False))["mode"], "paper")
        self.assertEqual(self.panel({k: v for k, v in CONFIG.items() if k != "np_shadow_only"})["mode"], "paper")
        self.assertFalse(mb.DEFAULTS["np_shadow_only"])                 # the code's default: off
        self.assertNotIn("mode", mb.tick_msg({"balance": 100.0, "positions": {}}, CONFIG, {}, None, 1, {}))

    def test_the_page_shows_the_panels_mode_on_its_badge(self):
        with open(mb.PAGE, encoding="utf-8") as fh:
            page = fh.read()
        self.assertEqual(len(re.findall(r'<span class="badge o" id="modeBadge">paper</span>', page)), 1)
        self.assertIn('var mode = typeof D.mode === "string" && D.mode ? D.mode.slice(0, 40) : "paper"', page)
        self.assertIn('txt(mb, mode);', page)
        self.assertIn('"mode"', re.search(r"var STATIC = \[[^\]]*\]", page).group(0))   # a tick never drops it
        if shutil.which("node"):                                        # the script still parses
            script = max(re.findall(r"<script(?: [^>]*)?>(.*?)</script>", page, re.S), key=len)
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
                fh.write(script)
            self.addCleanup(os.remove, fh.name)
            r = subprocess.run(["node", "--check", fh.name], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_config_json_the_prompts_and_the_log_say_it(self):
        with open(mb.CONFIG, encoding="utf-8") as fh:
            raw = json.load(fh)
        self.assertIsInstance(raw["np_shadow_only"], bool)                # the owner's switch, on or off
        self.assertFalse(mb.DEFAULTS["np_shadow_only"])
        self.assertEqual((raw["shadow_only_max_open"], mb.DEFAULTS["shadow_only_max_open"]), (40, 40))
        note = raw["_shadow_only"]
        for text in ("voľba majiteľa", "-28 %", "-19 %", "7-9 %", "Nezaúčtuje žiadny obchod", "zostatok sa nemení",
                     "shadow_weight", "shadow_only_max_open", "rec_max_keys", "paper · shadow only"):
            self.assertIn(text, note)
        for path in (mb.PROMPT, mb.PROMPT_SNIPE):
            with open(path, encoding="utf-8") as fh:
                p = fh.read()
            lines = [x for x in p.splitlines() if "np_shadow_only" in x]
            self.assertEqual(len(lines), 1, path)
            self.assertIn("bot nič nekúpi", lines[0])
        self.assertTrue(mb.snipe_on(CONFIG))
        self.assertEqual(mb.shadow_only(CONFIG), CONFIG.get("np_shadow_only") is True)   # the owner's switch


class Replays(unittest.TestCase):
    """The backtests judge what each config would BOOK: SHADOW ONLY is the live book's switch, never theirs."""

    def test_a_backtest_on_a_shadow_only_config_replays_its_bookings(self):
        import test_backtest as TB
        bt = SN.mb_backtest()
        got = []

        def fake(tape, tasks, jobs=None, budget_s=None, progress=None):
            got.extend(cfg_ for key, cfg_, since, until, mem, opts in tasks)
            return {key: {"trades": [], "metrics": bt.replay.metrics([], 100.0), "memory": None, "stats": {}}
                    for key, cfg_, since, until, mem, opts in tasks}

        with unittest.mock.patch.object(bt, "run_many", fake):
            bt.backtest(cfg=dict(CONFIG), tape=TB.KeepRule.Tape(), jobs=1, live_check=False,
                        grid={"combos": [{"np_snipe_stop_pct": -15.0}]})
        self.assertTrue(got)
        self.assertEqual([c["np_shadow_only"] for c in got], [False] * len(got))

    def test_a_live_check_replays_each_run_as_it_booked(self):
        R = SN.mb_replay()
        got = []

        def fake(tape_, c, since, until, cfg_at=None, **kw):
            got.append((c, cfg_at(1500.0)))
            return {"trades": []}

        trades = [{"k": "create", "m": "a", "t": 1001.0, "bondingCurveKey": "ck"},
                  {"k": "buy", "m": "a", "t": 1002.0, "usd": 10.0},
                  {"k": "sell", "m": "a", "t": 1003.0, "usd": 9.0, "final": True, "pnl": -1.0, "pnl_pct": -10.0},
                  {"k": "stop", "t": 2000.0}]
        for line, want in (({"np_min_age_s": 45}, False), ({"np_shadow_only": True}, True), (None, False)):
            with self.subTest(line=line):
                start = [] if line is None else [{"k": "start", "t": 1000.0, "v": 2, "cfg": line, "bal": 100.0}]
                got.clear()
                with unittest.mock.patch.object(R, "replay", fake):
                    R.live_check(R.tape_of(start + trades), dict(CONFIG))
                self.assertTrue(got)
                for c in got[0]:
                    self.assertEqual(bool(c["np_shadow_only"]), want)


# ---------------------------------------------------------------- the BOOK RESET

NIGHT_ID = "2026-11-29"


def book(balance=47.79, positions=None, night=True):
    """A state.json after a losing night: the current night started at $100 and is at $47.79, with its trades, a
    history, a last night, shadows and a LEARNER summary."""
    st = {"balance": balance, "positions": positions or {}, "holders": {}, "rug_cache": {},
          "nights": [{"id": "2026-11-28", "start": 100.0, "end": 72.0, "pnl": -28.0, "trades": 40, "wins": 9,
                      "best": 3.1, "worst": -2.2, "flagged": 50, "scans": 0}],
          "last_night": {"id": "2026-11-28", "start_equity": 100.0, "trades": [{"symbol": "OLD", "pnl": -1.0}],
                         "curve": [[1764280000, 100.0], [1764290000, 72.0]], "decisions": []},
          "shadow": {"n": 4, "wins": 1, "sum": -12.5, "by": {"learner": {"n": 1, "wins": 0, "sum": -5.0},
                                                             "risk": {"n": 3, "wins": 1, "sum": -7.5}},
                     "closed": [{"symbol": "SH", "pnl_pct": -3.0}], "open": []},
          "learner_summary": {"samples": 40, "min_samples": 8},
          "night": None}
    if night:
        st["night"] = {"id": NIGHT_ID, "start_equity": 100.0, "started": "2026-11-28T23:00:01Z", "scans": 0,
                       "flagged": 30, "checked": 30, "filtered": 2, "lines": 3, "last_rug": None, "flags": [],
                       "trades": [{"symbol": "LOSS", "pnl": -5.0, "pnl_pct": -50.0, "cost": 10.0}], "entered": [],
                       "streak": 2, "cooldown_until": 0,
                       "curve": [[1764370000, 100.0], [1764373600, 81.2], [1764377200, 47.79]],
                       "decisions": [{"t": "2026-11-29T00:00:00Z", "time": "01:00:00", "agent": "LOGGER", "coin": None,
                                      "action": "start", "text": "night", "n": 1}]}
    return st


class Reset(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.out = []

    def write(self, st, panel=True):
        mb.write_json(os.path.join(self.dir, "state.json"), st)
        if panel:
            mb.write_json(os.path.join(self.dir, "panel.json"), {"updated": "2026-11-29T05:00:00Z", "balance": 47.79,
                                                                 "watch": [{"symbol": "X"}]})
        for name in ("memory.json", "memory_snipe.json"):
            with open(os.path.join(self.dir, name), "w", encoding="utf-8") as fh:
                json.dump({"v": 1, "labels": {}, "samples": 3}, fh)

    def files(self):
        """Every file in the data dir, by its path, with its bytes."""
        out = {}
        for root, _, names in os.walk(self.dir):
            for name in names:
                p = os.path.join(root, name)
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, self.dir)] = fh.read()
        return out

    def reset(self, *extra, balance="100"):
        return mb.main(["reset", "--data", self.dir, "--balance", balance] + list(extra), out=self.out.append)

    def test_a_dry_run_prints_the_plan_and_writes_nothing(self):
        self.write(book())
        before = self.files()
        self.assertEqual(self.reset("--dry-run"), 0)
        self.assertEqual(self.files(), before)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "archive")))
        self.assertIn("balance $47.79 -> $100.00 (paper, the owner's choice)", self.out)
        self.assertIn("would write state.json, the original archived first to archive/state-2026-11-29-before-reset.json",
                      self.out)
        self.assertIn("would write panel.json, the original archived first to archive/panel-2026-11-29-before-reset.json",
                      self.out)
        self.assertIn("the night's log: LOGGER book reset to $100.00 (paper, owner's choice): was $47.79", self.out)
        self.assertEqual(self.out[-1], "DRY RUN: nothing written")

    def test_a_reset_archives_first_byte_for_byte_and_closes_the_night_with_its_real_pnl(self):
        """The night open at the reset is closed as close_night() closes it: its start, its end (the book before the
        reset), its real P&L and trades go into the history; the bot's next start opens a new night at the new
        balance. Never a night rewritten to 0 % (the review's p3: a -$52.21 day read +$0.00 after a reset)."""
        st0 = book()
        self.write(st0)
        before = self.files()
        self.assertEqual(self.reset(), 0, self.out)
        after = self.files()
        self.assertEqual(after["archive/state-2026-11-29-before-reset.json"], before["state.json"])
        self.assertEqual(after["archive/panel-2026-11-29-before-reset.json"], before["panel.json"])
        for name in ("memory.json", "memory_snipe.json"):
            self.assertEqual(after[name], before[name])                 # the memories untouched
        self.assertFalse([k for k in after if k.endswith((".tmp", mb.RESET_TMP))])
        st = mb.read_json(os.path.join(self.dir, "state.json"), {})
        self.assertEqual((st["balance"], st["night"]), (100.0, None))
        row = st["nights"][-1]
        self.assertEqual({k: row[k] for k in ("id", "start", "end", "pnl", "trades", "wins", "worst", "flagged")},
                         {"id": NIGHT_ID, "start": 100.0, "end": 47.79, "pnl": -52.21, "trades": 1, "wins": 0,
                          "worst": -5.0, "flagged": 30})
        self.assertEqual(row["reset"]["to"], 100.0)
        self.assertEqual(st["nights"][:-1], st0["nights"])              # the earlier history untouched
        last = st["last_night"]
        self.assertEqual((last["id"], last["start_equity"], last["curve"], last["trades"]),
                         (NIGHT_ID, 100.0, st0["night"]["curve"], st0["night"]["trades"]))   # as it was: never flattened
        self.assertEqual(last["decisions"][-1]["text"], "book reset to $100.00 (paper, owner's choice): was $47.79 · "
                                                       "the night closes at $47.79 (-52.21), a new one starts at $100.00")
        self.assertEqual((last["decisions"][-1]["agent"], last["decisions"][-1]["action"], last["decisions"][-1]["n"],
                          last["lines"]), ("LOGGER", "reset", 4, 4))
        self.assertEqual([(r["token"], r["from"], r["to"]) for r in st["resets"]], [(None, 47.79, 100.0)])
        for k in ("shadow", "learner_summary", "rug_cache", "positions"):
            self.assertEqual(st[k], st0[k], k)                          # untouched
        # the page: panel.json by the bot's own panel() on the new book: a night at $100, no trades, the reset's line
        p = mb.read_json(os.path.join(self.dir, "panel.json"), {})
        self.assertEqual((p["balance"], p["equity"], p["night"]["start_equity"], p["night"]["id"], p["trades"]),
                         (100.0, 100.0, 100.0, NIGHT_ID, []))
        self.assertEqual(p["curve"], [])
        self.assertEqual(p["log"][-1]["text"], "book reset to $100.00 (paper, owner's choice): was $47.79")
        self.assertEqual(p["nights"][-1]["pnl"], -52.21)
        self.assertEqual(p["mode"], MODE_NOW)
        self.assertEqual(set(p), set(mb.panel(st, CONFIG, {}, None)))
        self.assertEqual(self.out[-1], "RESET: the book is $100.00")
        # the bot goes on from it: a new night at $100, RISK as on a fresh night, the closed one in the history
        n = mb.Night(self.dir, E.np_cfg(), E.CurveMarket(), E.T0, lambda *a: None)
        self.addCleanup(n.np_close)
        n.begin(NIGHT_ID)
        self.assertEqual((n.state["balance"], n.equity({}), n.state["night"]["start_equity"], n.state["night"]["trades"]),
                         (100.0, 100.0, 100.0, []))
        self.assertIsNone(n.why_no_entries(400, {}))
        n.close_night()
        self.assertEqual([(r["id"], r["start"], r["pnl"]) for r in n.state["nights"][-2:]],
                         [(NIGHT_ID, 100.0, -52.21), (NIGHT_ID, 100.0, 0.0)])

    def test_once_a_token_applies_it_once_for_the_job_chain(self):
        """--once TOKEN (memebot.yml's MEMEBOT_RESET step, before each job's bot): the first job applies it, every
        later one finds it in state.json and changes nothing; a new token resets again; a bad token is refused."""
        self.write(book())
        self.assertEqual(self.reset("--once", "reset-1"), 0, self.out)
        st1 = self.files()
        self.out.clear()
        self.assertEqual(self.reset("--once", "reset-1", balance="250"), 0)
        self.assertEqual(self.files(), st1)                             # applied before: nothing written
        self.assertTrue(self.out[-1].startswith("ALREADY RESET: the reset 'reset-1' was applied at "), self.out)
        self.assertEqual(self.reset("--once", "reset-2", balance="120"), 0)
        st = mb.read_json(os.path.join(self.dir, "state.json"), {})
        self.assertEqual([(r["token"], r["from"], r["to"]) for r in st["resets"]],
                         [("reset-1", 47.79, 100.0), ("reset-2", 100.0, 120.0)])
        self.assertEqual(st["balance"], 120.0)
        before = self.files()
        for bad in ("a b", "x" * 65, "../x", ""):
            with self.subTest(token=bad):
                self.assertEqual(self.reset("--once", bad), 1)
                self.assertEqual(self.files(), before)
        with open(os.path.join(E.mb.HERE, "..", ".github", "workflows", "memebot.yml"), encoding="utf-8") as fh:
            wf = fh.read()
        step = wf[wf.index("- name: The owner's book reset"):wf.index("- name: The night")]
        self.assertIn("if: vars.MEMEBOT_RESET != ''", step)
        self.assertIn('python3 memebot/bot.py reset --data memedata --balance "$BAL" --once "$TOKEN"', step)
        self.assertLess(wf.index("- name: The owner's book reset"), wf.index("python3 memebot/bot.py run"))
        self.assertIn("RESET: ${{ vars.MEMEBOT_RESET }}", step)          # through env, never into the script itself

    def test_a_failure_while_replacing_is_said_and_leaves_no_temp_file(self):
        """The review's p7: os.replace fails (ENOSPC). The book is replaced first and its view second: a failure on
        the book replaces nothing; one on the view says the book is reset and the page catches up on the bot's next
        save. Never a traceback, never a temp file left."""
        real = os.replace
        for fail_on, first in (("state.json", "NOT RESET: OSError: [Errno 28] No space left on device while replacing "
                                              "state.json · nothing replaced"),
                               ("panel.json", "RESET, BUT: state.json is replaced (the book is $100.00) and panel.json "
                                              "is not")):
            with self.subTest(fail_on=fail_on):
                shutil.rmtree(self.dir, ignore_errors=True)
                os.makedirs(self.dir)
                self.write(book())
                self.out.clear()

                def boom(src, dst, fail_on=fail_on):
                    if dst.endswith(fail_on):
                        raise OSError(28, "No space left on device")
                    return real(src, dst)

                with unittest.mock.patch.object(mb.os, "replace", boom):
                    self.assertEqual(self.reset(), 1)
                self.assertTrue(self.out[-1].startswith(first), self.out[-1])
                self.assertFalse([k for k in self.files() if k.endswith(mb.RESET_TMP)])
                bal = mb.read_json(os.path.join(self.dir, "state.json"), {})["balance"]
                self.assertEqual(bal, 47.79 if fail_on == "state.json" else 100.0)

    def test_refused_while_positions_are_open(self):
        held = {"mint1": {"symbol": "ABC", "cost": 10.0}, "mint2": {"symbol": "DEF", "cost": 5.0}}
        self.write(book(positions=held))
        before = self.files()
        self.assertEqual(self.reset(), 1)
        self.assertEqual(self.files(), before)
        self.assertTrue(self.out[-1].startswith("NOT RESET: 2 positions open (ABC, DEF) · each was sized on the old "
                                                "book"), self.out)
        self.out.clear()
        self.assertEqual(self.reset("--dry-run"), 1)                    # a dry run says the same
        self.assertTrue(self.out[-1].startswith("NOT RESET: 2 positions open"))
        self.write(book(positions=["junk"]))
        self.assertEqual(self.reset(), 1)
        self.assertIn("state.json's positions are not readable", self.out[-1])
        # through the command line: exit 1
        self.write(book(positions=held))
        r = subprocess.run([sys.executable, os.path.join(E.mb.HERE, "bot.py"), "reset", "--data", self.dir, "--balance",
                            "100"], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", MEMEBOT_LIVE="0", MEMEBOT_FEEDS="0"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("NOT RESET: 2 positions open (ABC, DEF)", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "archive")))

    def test_the_archives_are_numbered_never_overwritten(self):
        self.write(book())
        states = []
        for bal in ("100", "120", "90.5"):
            with open(os.path.join(self.dir, "state.json"), "rb") as fh:
                states.append(fh.read())
            self.assertEqual(self.reset(balance=bal), 0, self.out)
        arch = os.path.join(self.dir, "archive")
        self.assertEqual(sorted(os.listdir(arch)), [
            "panel-2026-11-29-before-reset-2.json", "panel-2026-11-29-before-reset-3.json",
            "panel-2026-11-29-before-reset.json", "state-2026-11-29-before-reset-2.json",
            "state-2026-11-29-before-reset-3.json", "state-2026-11-29-before-reset.json"])
        for name, body in zip(("state-2026-11-29-before-reset.json", "state-2026-11-29-before-reset-2.json",
                               "state-2026-11-29-before-reset-3.json"), states):
            with open(os.path.join(arch, name), "rb") as fh:
                self.assertEqual(fh.read(), body)
        st = mb.read_json(os.path.join(self.dir, "state.json"), {})
        self.assertEqual((st["balance"], st["night"]), (90.5, None))
        self.assertEqual([(r["from"], r["to"]) for r in st["resets"]], [(47.79, 100.0), (100.0, 120.0), (120.0, 90.5)])
        self.assertEqual([r["pnl"] for r in st["nights"]], [-28.0, -52.21])     # the night closed once, at the first

    def test_no_night_open_and_garbage(self):
        self.write(book(night=False), panel=False)                      # between nights, no panel.json yet
        self.assertEqual(self.reset(), 0, self.out)
        self.assertIn("no night open: the next night starts at $100.00 (the bot takes its start from the book)", self.out)
        self.assertIn("writes panel.json (none there yet)", self.out)
        st = mb.read_json(os.path.join(self.dir, "state.json"), {})
        self.assertEqual((st["balance"], st["night"], st["last_night"]), (100.0, None, book()["last_night"]))
        self.assertEqual(st["nights"], book()["nights"])                # nothing to close: the history as it was
        self.assertEqual(os.listdir(os.path.join(self.dir, "archive")), ["state-2026-11-28-before-reset.json"])
        p = mb.read_json(os.path.join(self.dir, "panel.json"), {})
        # the review's p8: the page shows the new book, never last night's $100 start beside it (or a +$33.90 jump)
        self.assertEqual((p["balance"], p["equity"], p["night"]["start_equity"], p["trades"], p["curve"]),
                         (100.0, 100.0, 100.0, [], []))
        # bad balances: refused, nothing written
        for bal in ("0", "-5", "nan", "inf", "1e12"):
            with self.subTest(balance=bal):
                before = self.files()
                self.assertEqual(self.reset(balance=bal), 1)
                self.assertEqual(self.files(), before)
                self.assertTrue(self.out[-1].startswith("NOT RESET: the balance must be"), self.out[-1])
        with self.assertRaises(SystemExit) as cm, unittest.mock.patch("sys.stderr"):
            mb.main(["reset", "--data", self.dir], out=self.out.append)
        self.assertEqual(cm.exception.code, 2)
        # no book, or one that is not JSON: refused, never overwritten
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        self.assertEqual(mb.main(["reset", "--data", empty, "--balance", "100"], out=self.out.append), 1)
        self.assertEqual(os.listdir(empty), [])
        with open(os.path.join(self.dir, "state.json"), "w") as fh:
            fh.write("{not json")
        before = self.files()
        self.assertEqual(self.reset(), 1)
        self.assertEqual(self.files(), before)
        self.assertIn("is missing or not a JSON object", self.out[-1])
        # a hand-edited night id never names a path outside the archive
        st = book()
        st["night"]["id"] = "../../etc/x y"
        st["balance"] = "junk"
        self.write(st)
        self.assertEqual(self.reset(), 0, self.out)
        names = os.listdir(os.path.join(self.dir, "archive"))
        self.assertIn("state-etc_x_y-before-reset.json", names)
        self.assertIn("book reset to $100.00 (paper, owner's choice): was 'junk' (not a number)",
                      mb.read_json(os.path.join(self.dir, "state.json"), {})["last_night"]["decisions"][-1]["text"])
        self.assertEqual(mb.archive_path(self.dir, "state.json", None), os.path.join(
            self.dir, "archive", "state-none-before-reset.json"))

    def test_a_failure_before_the_replace_changes_nothing(self):
        self.write(book())
        before = self.files()
        with unittest.mock.patch.object(mb.shutil, "copy2", side_effect=OSError("disk full")):
            self.assertEqual(self.reset(), 1)
        self.assertEqual(self.out[-1], "NOT RESET: OSError: disk full · nothing replaced")
        after = self.files()
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("archive")}, before)


if __name__ == "__main__":
    unittest.main()
