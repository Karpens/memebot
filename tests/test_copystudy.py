"""memebot/copystudy.py, the copy-trading study: the chain curve (the trades of a slot in the order their reserves
chain, a monotone clock from whole-second blockTimes, a coin fetched twice is one), a copy's fill and exits on a
hand-made coin (our latency, the wallet's sell, the window's end, the creator and the bundle left out), the fast clock
exits against study.simulate itself, and three synthetic worlds: (i) wallets with no skill -> no pass, and the
selection does not move when the held-out coins change; (ii) a planted skilled wallet whose buys come before rises
that last beyond our latency -> found on the first part, passes on the held-out part; (iii) planted snipers (one in
the create's own block, one 2 s in) whose gains are gone within our latency -> on top of the first part's leaderboard
by their own P&L, their copies fail (the reason copy-trading usually fails). And the command line end to end.
Offline: every coin, wallet and trade is made up (memebot/wallets.py's output format), never a claim about real
coins."""

import collections
import contextlib
import io
import json
import math
import os
import random
import shutil
import tempfile
import unittest
import unittest.mock

from _load import load

os.environ["MEMEBOT_LIVE"] = "0"
os.environ["MEMEBOT_FEEDS"] = "0"
cs = load("memebot", "copystudy")
st = cs.study
K_INT = 30 * 10 ** 9 * 1073 * 10 ** 12
RTOK0 = 7931 * 10 ** 11
START = 1795680000                       # 2026-11-26T08:00:00Z, a whole second
SOL_USD = 200.0


class Curve(object):
    """A standard pump.fun curve in integer lamports and base units; a buy that would take more than the real tokens
    left takes what is left and completes it."""

    def __init__(self):
        self.vsol, self.vtok, self.rtok = 30 * 10 ** 9, 1073 * 10 ** 12, RTOK0

    def buy(self, lamports):
        v = self.vsol + int(lamports)
        t = -(-K_INT // v)
        got = self.vtok - t
        if got >= self.rtok:
            t = self.vtok - self.rtok
            v = -(-K_INT // t)
            got = self.rtok
        sol = v - self.vsol
        self.vsol, self.vtok, self.rtok = v, t, self.rtok - got
        return sol, got

    def sell(self, units):
        units = int(units)
        t = self.vtok + units
        v = -(-K_INT // t)
        sol = self.vsol - v
        self.vsol, self.vtok, self.rtok = v, t, self.rtok + units
        return sol, units


def coin_lines(mint, t0, rows, creator, slot0=400000000, tag="t", window=600.0, complete=True, covered_to=None):
    """wallets.py's lines for one coin: rows [(age, wallet, "buy", SOL) or (age, wallet, "sell", "all" | tokens)] in
    time order, on an integer curve (a sell of more than the wallet holds sells what it holds; nothing after the
    curve completes); the create's slot is slot0 (age 0), a slot every 0.4 s, blockTime the whole second."""
    c = Curve()
    held = {}
    out = []
    for pos, (age, who, side, amt) in enumerate(rows):
        if c.rtok <= 0:
            break
        if side == "buy":
            sol, tok = c.buy(int(round(amt * 1e9)))
            held[who] = held.get(who, 0) + tok
        else:
            have = held.get(who, 0)
            q = have if amt == "all" else min(have, int(amt))
            if q <= 0:
                continue
            sol, tok = c.sell(q)
            held[who] = have - q
        line = {"k": "trade", "mint": mint, "sig": "%s-%d" % (mint, pos), "slot": slot0 + int(max(0.0, age) / 0.4),
                "t": int(math.floor(t0 + age)), "wallet": who, "buy": side == "buy", "sol": sol / 1e9,
                "tokens": tok / 1e6, "vsol": c.vsol / 1e9, "vtok": c.vtok / 1e6, "rsol": (c.vsol - 30 * 10 ** 9) / 1e9,
                "path": "event_cpi", "ix": 0, "pos": pos}
        if c.rtok == 0:
            line["x"] = 1
        out.append(line)
    summ = {"k": "coin", "mint": mint, "curve": "curve-" + mint, "t0": float(t0), "creator": creator,
            "symbol": mint[:6].upper(), "sol_usd": SOL_USD, "window_s": window, "lo": t0 - 120.0, "hi": t0 + window,
            "sigs": len(out), "txs": len(out), "trades": len(out), "pages": 1, "calls": len(out) + 1,
            "paths": {"event_log": 0, "event_cpi": len(out), "fallback": 0},
            "tx_kinds": {"trade": len(out), "no_trade": 0, "failed": 0, "undecodable": 0, "missing": 0},
            "cpi_tags": {"le": len(out), "sha": 0}, "complete": complete, "why": None if complete else "budget: calls",
            "covered_to": t0 + window if complete else covered_to, "create_slot": slot0, "tag": tag,
            "fetched": "2026-11-30T00:00:00Z"}
    return out, summ


def write(folder, coins, tag="run1"):
    """[(lines, summary)] into folder/<tag>/trades.jsonl, the way wallets.py fetch writes them."""
    d = os.path.join(folder, tag)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "trades.jsonl"), "a", encoding="utf-8") as fh:
        for lines, summ in coins:
            for x in lines:
                fh.write(json.dumps(x) + "\n")
            fh.write(json.dumps(summ) + "\n")
    return folder


class World(object):
    """A made-up market of new coins, one every few minutes over `hours`: each one's creator buys in the create's own
    slot (and dumps it all at 60-590 s half the time), a bundler or two often with it, then 12-24 noise buys by a pool
    of `pool` wallets (sizes 0.05-0.6 SOL, at 4-590 s; 85 % of them sold again by the same wallet 5-200 s later): a
    market that drifts down, as new coins do. Planted on top:
      skilled: on half the coins one of the skilled wallets (SKILL, SKILL2: a pass must never rest on one wallet)
               buys 0.5 SOL at 20-300 s, ten follower buys of follow_sol (1 SOL) come 3-39 s after it (a rise that
               lasts), the skilled wallet sells at +60 s, the followers dump from +70 s;
      sniper:  on 60 % of the coins SNIPE1 buys 1 SOL in the create's own slot, four bots pump 1.5 SOL each within
               the first second, SNIPE1 sells at 1.2 s, the bots dump by 1.7 s; and SNIPE2 does the same at 2.05 s
               (just copyable): bots in at 2.2-2.65 s, SNIPE2 out at 2.75 s, the bots out by 3.0 s, before any copy
               can fill (2 s + 1.5 s).
    held_seed: the coins created from `held_from` on are drawn from another seed (the leakage test)."""

    def __init__(self, n=200, hours=40.0, seed=1, pool=300, skilled=False, sniper=False, held_seed=None,
                 held_from=None, follow_sol=1.0, skilled_wallets=("SKILL", "SKILL2"), sniper_bots=None):
        self.coins = []
        span = hours * 3600.0
        for i in range(n):
            t0 = START + int(i * span / n)
            s = seed if held_seed is None or held_from is None or t0 < held_from else held_seed
            rng = random.Random("%s:%d" % (s, i))
            self.coins.append(self.coin(i, t0, rng, pool, skilled, sniper, follow_sol, skilled_wallets, sniper_bots))

    @staticmethod
    def coin(i, t0, rng, pool, skilled, sniper, follow_sol=1.0, skilled_wallets=("SKILL", "SKILL2"),
             sniper_bots=None):
        mint = "coin%04d" % i
        dev = "dev%04d" % i
        rows = [(0.0, dev, "buy", rng.uniform(0.2, 1.5))]
        for b in range(rng.choice((0, 0, 1, 2))):
            rows.append((0.0, "bundler%02d" % rng.randrange(20), "buy", rng.uniform(0.3, 1.0)))
        if sniper and rng.random() < 0.6:
            rows.append((0.0, "SNIPE1", "buy", 1.0))
            bots = ["pumpbot%02d" % rng.randrange(10) for _ in range(4)]
            rows += [(0.4 + 0.2 * k, b, "buy", 1.5) for k, b in enumerate(bots)]
            rows.append((1.2, "SNIPE1", "sell", "all"))
            rows += [(1.4 + 0.1 * k, b, "sell", "all") for k, b in enumerate(bots)]
        if sniper and rng.random() < 0.6:
            rows.append((2.05, "SNIPE2", "buy", 1.0))
            bots = ["pumpbot%02d" % rng.randrange(10, 20) for _ in range(4)]
            if sniper_bots == "late":                   # the trap: the bots pump past our fill (3.55 s), then dump
                rows += [(2.2 + 0.4 * k, b, "buy", 1.5) for k, b in enumerate(bots)]
                rows.append((3.0, "SNIPE2", "sell", "all"))
                rows += [(4.0 + 0.6 * k, b, "sell", "all") for k, b in enumerate(bots)]
            else:
                rows += [(2.2 + 0.15 * k, b, "buy", 1.5) for k, b in enumerate(bots)]
                rows.append((2.75, "SNIPE2", "sell", "all"))
                rows += [(2.85 + 0.05 * k, b, "sell", "all") for k, b in enumerate(bots)]
        later = []
        for _ in range(rng.randint(12, 24)):
            a = rng.uniform(4.0, 590.0)
            who = "noise%03d" % rng.randrange(pool)
            later.append((a, who, "buy", rng.uniform(0.05, 0.6)))
            if rng.random() < 0.85:
                s = a + rng.uniform(5.0, 200.0)
                if s < 598.0:
                    later.append((s, who, "sell", "all"))
        if rng.random() < 0.5:
            later.append((rng.uniform(60.0, 590.0), dev, "sell", "all"))
        if skilled and rng.random() < 0.5:
            a = rng.randint(20, 300) + 0.1
            who = skilled_wallets[rng.randrange(len(skilled_wallets))]
            later.append((a, who, "buy", 0.5))
            fol = ["follower%02d" % rng.randrange(40) for _ in range(10)]
            later += [(a + 3.0 + 4.0 * k, f, "buy", follow_sol) for k, f in enumerate(fol)]
            later.append((a + 60.1, who, "sell", "all"))
            later += [(a + 70.0 + 3.5 * k, f, "sell", "all") for k, f in enumerate(fol)]
        later.sort(key=lambda r: r[0])
        lines, summ = coin_lines(mint, t0, rows + later, dev)
        return lines, summ

    def write(self, folder):
        return write(folder, self.coins)


def noise_rows(rng, pool, dev):
    """World's no-skill part of a coin: the creator's buy (and dump half the time), a bundler or two, 12-24 noise
    buys of a pool of wallets, most sold again."""
    rows = [(0.0, dev, "buy", rng.uniform(0.2, 1.5))]
    for b in range(rng.choice((0, 0, 1, 2))):
        rows.append((0.0, "bundler%02d" % rng.randrange(20), "buy", rng.uniform(0.3, 1.0)))
    later = []
    for _ in range(rng.randint(12, 24)):
        a = rng.uniform(4.0, 590.0)
        who = "noise%03d" % rng.randrange(pool)
        later.append((a, who, "buy", rng.uniform(0.05, 0.6)))
        if rng.random() < 0.85:
            s = a + rng.uniform(5.0, 200.0)
            if s < 598.0:
                later.append((s, who, "sell", "all"))
    if rng.random() < 0.5:
        later.append((rng.uniform(60.0, 590.0), dev, "sell", "all"))
    return rows, later


def null_world(n=160, hours=32.0, seed=1, pool=120, pump_p=0.6, repeat=True, hot=False, drift=0.6):
    """A FAIR no-skill world (the review's nullworld.py): pumps nobody can time (one-off pump wallets at random times,
    heavy-tailed sizes), noise wallets buying at random, repeat buyers (3-8 buys in one coin, as DCA and volume bots
    do); hot: every coin of both parts is a hot regime (steady buying by one-off wallets and early pumps), where
    copying ANYONE beats the costs. The best wallets of the first part look good there by luck; no wallet has an edge:
    every pass is a false one."""
    coins = []
    span = hours * 3600.0
    for i in range(n):
        t0 = START + int(i * span / n)
        rng = random.Random("null:%s:%d" % (seed, i))
        dev = "dev%04d" % i
        rows, later = noise_rows(rng, pool, dev)
        if repeat and rng.random() < 0.5:
            who = "noise%03d" % rng.randrange(pool)
            a = rng.uniform(4.0, 400.0)
            for k in range(rng.randint(3, 8)):
                later.append((a + 6.0 * k, who, "buy", rng.uniform(0.05, 0.4)))
            later.append((a + rng.uniform(60, 180), who, "sell", "all"))
        pumps = 1
        if hot:
            later += [(rng.uniform(4.0, 595.0), "drift-%d-%d" % (i, q), "buy", rng.uniform(0.1, drift))
                      for q in range(rng.randint(20, 60))]
        for j in range(pumps):
            if rng.random() < (0.9 if hot else pump_p):
                a = rng.uniform(4.0, 40.0) if hot else rng.uniform(5.0, 450.0)
                size = min(60.0, rng.paretovariate(1.6) * 4.0)
                k = rng.randint(5, 25)
                fol = ["pumper-%d-%d-%d" % (i, j, q) for q in range(k)]
                dur = rng.uniform(15.0, 120.0)
                later += [(a + dur * q / k, f, "buy", size / k) for q, f in enumerate(fol)]
                dump_at = a + dur + rng.uniform(5.0, 150.0)
                later += [(min(597.0, dump_at + rng.uniform(0, 40)), f, "sell", "all") for f in fol]
        later.sort(key=lambda r: r[0])
        coins.append(coin_lines("coin%04d" % i, t0, rows + later, dev))
    return coins


def run(folder, **kw):
    args = dict(boot=300, random_draws=60, seed=7)
    args.update(kw)
    return cs.run(folder, **args)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="copystudy-test-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def folder(self, name):
        p = os.path.join(self.dir, name)
        os.makedirs(p, exist_ok=True)
        return p


class TheCurve(Base):
    def test_a_slot_is_put_in_the_order_its_reserves_chain(self):
        lines, _ = coin_lines("m", START, [(0.0, "dev", "buy", 1.0), (5.0, "a", "buy", 0.5), (5.1, "b", "buy", 0.7),
                                           (5.2, "c", "buy", 0.2), (9.0, "a", "sell", "all")], "dev")
        same = lines[1:4]
        for x in same:
            x["slot"] = same[0]["slot"]
        shuffled = [lines[0], same[2], same[0], same[1], lines[4]]
        for k, x in enumerate(shuffled):
            x["pos"] = k                              # the signature list's own order is wrong within the slot
        got, pairs = cs._order(shuffled)
        self.assertEqual([x["wallet"] for x in got], ["dev", "a", "b", "c", "a"])
        self.assertEqual(pairs, [4, 4])

    def test_the_clock_is_monotone_and_spreads_a_seconds_slots(self):
        lines = [{"t": 100, "slot": 10}, {"t": 100, "slot": 10}, {"t": 100, "slot": 11}, {"t": 100, "slot": 13},
                 {"t": 101, "slot": 14}, {"t": 101, "slot": 15}, {"t": 99, "slot": 16}]
        ts = cs._times(lines)
        self.assertEqual([round(t, 4) for t in ts], [100.0, 100.001, 100.4, 100.9, 101.0, 101.4, 101.4])
        self.assertEqual(ts, sorted(ts))

    def test_a_coin_fetched_twice_is_one_and_a_cut_coin_ends_at_its_cut(self):
        rows = [(0.0, "dev", "buy", 1.0)] + [(10.0 * k + 3, "w%d" % k, "buy", 0.3) for k in range(20)]
        lines, summ = coin_lines("mm", START, rows, "dev")
        part_lines = [x for x in lines if x["t"] < START + 100]
        _, part = coin_lines("mm", START, rows, "dev", complete=False, covered_to=START + 100)
        write(self.folder("t"), [(part_lines, part)], tag="run1")
        write(os.path.join(self.dir, "t"), [(lines, summ)], tag="run2")
        chains, counts, _ = cs.load(os.path.join(self.dir, "t"))
        self.assertEqual((len(chains), counts["complete"]), (1, 1))
        self.assertEqual(len(chains[0].events), len(lines))           # deduped by signature and place
        self.assertEqual(chains[0].end_t, START + 600)
        shutil.rmtree(os.path.join(self.dir, "t", "run2"))
        chains, counts, _ = cs.load(os.path.join(self.dir, "t"))
        self.assertEqual((counts["partial"], len(chains[0].events), chains[0].end_t),
                         (1, len(part_lines), START + 100))
        self.assertEqual(chains[0].ts[0], min(START, chains[0].events[0].t) - 1e-3)
        self.assertEqual((chains[0].vs[0], chains[0].rs[0]), (30.0, 0.0))     # the launch state: a create-slot trade


class Garbage(Base):
    def test_broken_lines_never_raise(self):
        """A trades file cut mid-line, lines that are not ours, wrong types in every field: loaded without a raise,
        the good coin still there."""
        lines, summ = coin_lines("good", START, [(0.0, "dev", "buy", 1.0), (5.0, "a", "buy", 0.5)], "dev")
        d = self.folder("t/run1")
        bad = [{"k": "trade", "mint": "good", "sig": ["x"], "ix": {"a": 1}, "slot": "s", "t": "x", "wallet": 5},
               {"k": "trade", "mint": "good", "sig": "z", "ix": 0, "slot": True, "t": START + 9, "wallet": "w",
                "pos": "p", "buy": "yes", "sol": "1", "vsol": None, "vtok": "x", "rsol": [1]},
               {"k": "coin", "mint": "junk", "t0": "x"}, {"k": "coin", "mint": "junk2", "t0": START, "paths": [1],
                                                          "tx_kinds": "x", "covered_to": "y", "complete": "maybe"},
               {"k": "coin"}, ["not", "a", "dict"], 5, None]
        with open(os.path.join(d, "trades.jsonl"), "w") as fh:
            for x in lines + bad:
                fh.write(json.dumps(x) + "\n")
            fh.write(json.dumps(summ) + "\n")
            fh.write("{\"k\": \"trade\", \"mint\": \"go")          # cut mid-line
        probe_lines, probe = coin_lines("probed", START, [(0.0, "dev", "buy", 1.0)], "dev")
        probe["probe"] = True
        write(os.path.join(self.dir, "t"), [(probe_lines, probe)], tag="probe")
        chains, counts, _ = cs.load(os.path.join(self.dir, "t"))
        self.assertEqual([cv.mint for cv in chains], ["good"])
        self.assertEqual(counts["coins"], 4)
        self.assertEqual(counts["unusable"]["a probe only"], 1)     # a decoder check never reaches the study
        rep = run(os.path.join(self.dir, "t"))
        self.assertEqual(rep["verdict"]["pass"], [])


class Copying(Base):
    """One hand-made coin: what a copy fills at and when it leaves."""

    def setUp(self):
        super().setUp()
        rows = [(0.0, "dev", "buy", 1.0), (0.0, "bund", "buy", 0.5), (1.0, "early", "buy", 0.4),
                (5.0, "B", "buy", 0.5), (6.0, "C", "buy", 3.0), (20.0, "B", "sell", "all"), (30.0, "C", "sell", "all"),
                (40.0, "E", "buy", 0.5), (40.5, "E", "sell", "all"), (300.0, "dev", "sell", "all"),
                (590.0, "F", "buy", 0.2), (599.0, "G", "buy", 0.2)]
        self.lines, summ = coin_lines("hand", START, rows, "dev")
        write(self.folder("t"), [(self.lines, summ)])
        self.chains, self.counts, _ = cs.load(os.path.join(self.dir, "t"))
        self.cv = self.chains[0]
        self.buys, self.n = cs.buys_of(self.chains, 2.0, 1.5)
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        self.costs = st.Costs(cfg, 8.5)
        self.sim = st.Sim(self.costs, 1.5, 1.5, 0.0, "at", 1.0, 1.0, cs.INF)
        self.fixed = cs.fixed_policies(cfg)

    def buy(self, w):
        return next(b for b in self.buys if b.wallet == w)

    def state_after(self, k):
        x = self.lines[k]
        return x["vsol"], x["vtok"]

    def expect(self, k_in, k_out):
        vi, ti = self.state_after(k_in)
        vo, to = self.state_after(k_out)
        tok, cost, _ = self.costs.buy(vi, ti, SOL_USD)
        return (self.costs.sell(vo, to, tok, SOL_USD) - cost) / cost * 100

    def test_who_is_copyable(self):
        self.assertEqual(sorted(b.wallet for b in self.buys), ["B", "C", "E", "F", "G", "bund", "early"])
        self.assertEqual((self.n["creator_buys"], self.n["creator_sells"], self.n["creator_coins"]), (1, 1, 1))
        self.assertTrue(self.buy("bund").bundle)
        self.assertEqual(self.buy("early").why, "before the min delay")
        self.assertEqual(self.buy("G").why, "our fill past the window")
        self.assertEqual(sorted(b.wallet for b in self.buys if b.copyable), ["B", "C", "E", "F"])
        self.assertEqual(self.buy("B").sell_t, self.cv.events[5].t)
        self.assertIsNone(self.buy("F").sell_t)

    def test_the_fill_is_after_the_latency_and_the_exit_follows_the_wallet(self):
        tr, _ = cs.copy_trade(self.cv, self.buy("B"), "WS", self.sim, self.fixed)
        self.assertAlmostEqual(tr.fill, START + 5.0 + 1.5)
        self.assertAlmostEqual(tr.pnl, self.expect(4, 5))          # in after C's 3 SOL (at 6 s), out after B's sell
        self.assertEqual(tr.why, "the wallet sold")
        self.assertAlmostEqual(tr.exit, START + 20.0 + 1.5)
        tr, _ = cs.copy_trade(self.cv, self.buy("B"), "H30", self.sim, self.fixed)
        self.assertAlmostEqual(tr.pnl, self.expect(4, 6))          # out at 36.5 s: after C's sell at 30 s
        self.assertEqual(tr.why, "held 30 s")
        tr, _ = cs.copy_trade(self.cv, self.buy("B"), "WS", self.sim.but(l_in=0.5, l_out=0.5), self.fixed)
        self.assertAlmostEqual(tr.pnl, self.expect(3, 5))          # a faster copier fills before C's buy

    def test_a_wallet_that_sold_within_our_latency(self):
        tr, _ = cs.copy_trade(self.cv, self.buy("E"), "WS", self.sim, self.fixed)
        self.assertEqual(tr.why, "the wallet sold before our fill")
        self.assertAlmostEqual(tr.exit, START + 40.0 + 1.5 + 1.5)
        self.assertAlmostEqual(tr.pnl, self.expect(8, 8))          # in and out on the same state: the costs alone
        self.assertLess(tr.pnl, -5.0)

    def test_the_windows_end_is_a_sale_on_the_last_state_never_blind(self):
        tr, _ = cs.copy_trade(self.cv, self.buy("F"), "H30", self.sim, self.fixed)
        self.assertTrue(tr.wend)
        self.assertFalse(tr.blind)
        self.assertEqual(tr.why, "window end")
        self.assertAlmostEqual(tr.exit, START + 600.0)
        self.assertAlmostEqual(tr.pnl, self.expect(10, 11))        # the curve at 600 s: after G's buy at 599 s
        tr, _ = cs.copy_trade(self.cv, self.buy("F"), "WS", self.sim, self.fixed)
        self.assertTrue(tr.wend)

    def test_x1_and_the_stop_run_through_study_simulate(self):
        tr, _ = cs.copy_trade(self.cv, self.buy("B"), "X1", self.sim, self.fixed)
        self.assertIsNotNone(tr)
        tr2, _ = cs.copy_trade(self.cv, self.buy("C"), "WS-10", self.sim, self.fixed)
        self.assertIn(tr2.why, ("the wallet sold", "stop -10% (curve)"))


class FastPath(Base):
    def test_the_clock_exits_match_study_simulate(self):
        """fast_clock_exit is study.simulate for a clock-only exit, on random coins (completions, the window's end,
        sells before and after our fill), every fill model."""
        rng = random.Random(5)
        coins = []
        for i in range(40):
            rows = [(0.0, "dev", "buy", rng.uniform(0.1, 2.0))]
            t = 0.0
            for _ in range(rng.randint(3, 60)):
                t += rng.expovariate(1 / 8.0)
                if t > 640:
                    break
                who = "w%d" % rng.randrange(8)
                big = 90.0 if rng.random() < 0.015 else rng.uniform(0.05, 3.0)   # 90 SOL: it completes
                rows.append((t, who, "buy", big) if rng.random() < 0.6 else (t, who, "sell", "all"))
            lines, summ = coin_lines("f%03d" % i, START + 1000 * i, rows, "dev")
            coins.append((lines, summ))
        write(self.folder("t"), coins)
        chains, _, _ = cs.load(os.path.join(self.dir, "t"))
        self.assertTrue(any(cv.cx[-1] for cv in chains))              # some curves complete
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        base = st.Sim(st.Costs(cfg, 8.5), 1.5, 1.5, 0.0, "at", 1.0, 1.0, cs.INF)
        sims = [base, base.but(l_in=3.5, l_out=3.5), base.but(haircut=0.85), base.but(l_in=0.0, l_out=0.2)]
        checked = 0
        seen = set()
        for cv in chains:
            for _ in range(25):
                dec = cv.ts[1] + rng.uniform(0, 620) if len(cv.ts) > 1 else cv.t0
                sim = rng.choice(sims)
                if rng.random() < 0.5:
                    h = rng.choice((0.0, 5.0, 30.0, 60.0, 300.0))
                    pol, dl = st.Hold(h), (lambda tf, h=h: tf + h)
                else:
                    ts = rng.choice((None, dec - 1.0, dec + 0.5, dec + rng.uniform(0, 200)))
                    pol, dl = cs.WalletSell(ts), (lambda tf, ts=ts: cs.INF if ts is None else max(ts, tf))
                a, wa = cs.fast_clock_exit(cv, dec, dl, sim)
                b, wb = st.simulate(cv, cv.mk, dec, pol, sim)
                if a is None and wa is None:
                    continue                                            # before the first trade: the slow path's
                self.assertEqual(a is None, b is None, (wa, wb))
                if a is None:
                    self.assertEqual(wa, wb)
                    continue
                for f in ("fill", "exit", "pnl", "gross", "pess"):
                    self.assertAlmostEqual(getattr(a, f), getattr(b, f), places=9, msg=(f, b.why))
                self.assertEqual((a.blind, a.complete), (b.blind, b.complete), b.why)
                seen.add((a.blind, a.complete))
                checked += 1
        self.assertGreater(checked, 500)
        self.assertGreaterEqual(len(seen), 3)                           # clock, window end and completion all met


class NoSkill(Base):
    def test_no_pass_and_the_selection_never_sees_the_held_out_coins(self):
        """(i) Only noise wallets: no combination passes. The same world with every held-out coin drawn again from
        another seed: every combination selects the same wallets with the same first-part numbers."""
        w = World(n=160, hours=32.0, seed=3)
        rep = run(w.write(self.folder("a")))
        self.assertEqual(rep["verdict"]["text"], "no copy rule beats costs on held-out data")
        self.assertEqual(rep["verdict"]["pass"], [])
        self.assertEqual(rep["tried"]["combos"], 42)
        self.assertGreater(rep["selection"]["copy_pool"], 20)
        alls = rep["baselines"]["all_wallets"]
        self.assertLess(alls["H60"]["held"]["mean"], 0)                # copying everyone pays the costs
        t0s = [c[1]["t0"] for c in w.coins]
        lo, hi = min(t0s), max(t0s) + 1e-3
        held_from = lo + 0.7 * (hi - lo) - 900.0                        # the embargo's coins and the held-out ones
        w2 = World(n=160, hours=32.0, seed=3, held_seed=99, held_from=held_from)
        self.assertNotEqual([c[0] for c in w.coins[-5:]], [c[0] for c in w2.coins[-5:]])
        rep2 = run(w2.write(self.folder("b")))
        a = {r["key"]: r for r in rep["combos"]}
        b = {r["key"]: r for r in rep2["combos"]}
        self.assertEqual(sorted(a), sorted(b))
        for k in a:
            self.assertEqual(a[k]["wallets"], b[k]["wallets"], k)
            self.assertEqual(a[k]["first"], b[k]["first"], k)
        self.assertEqual(rep["first_part_ranking"], rep2["first_part_ranking"])
        self.assertEqual(rep["leaderboard"]["wallets"], rep2["leaderboard"]["wallets"])
        self.assertTrue(any(a[k]["held"].get("mean") != b[k]["held"].get("mean") for k in a))   # it did change


class Skilled(Base):
    def test_a_skilled_wallet_is_found_and_passes_on_the_held_out_part(self):
        """(ii) SKILL buys before rises that last beyond our latency: first by the copy ranking on the first part, and
        a combination that copies it passes every gate on the held-out coins; random wallet sets of the same size do
        not come near it."""
        rep = run(World(n=200, hours=40.0, seed=4, skilled=True).write(self.folder("w")))
        self.assertEqual({r["wallet"] for r in rep["first_part_ranking"]["WS"][:2]}, {"SKILL", "SKILL2"})
        self.assertTrue(rep["verdict"]["text"].startswith("PASS"), rep["verdict"])
        passed = [r for r in rep["combos"] if r["passes"]]
        self.assertTrue(all({"SKILL", "SKILL2"} & set(r["wallets"]) for r in passed))
        ws5 = next(r for r in rep["combos"] if r["key"] == "copy · top 5 · WS")
        self.assertTrue(ws5["passes"], {k: v for k, v in ws5["gates"].items() if not v["ok"]})
        self.assertIn(ws5["top_wallet"], ("SKILL", "SKILL2"))
        self.assertLessEqual(ws5["random_sets"]["p"], 0.05)
        self.assertGreater(ws5["matched_coin"]["mean_diff"], 10)      # better than a random coin at the same age
        self.assertGreater(ws5["lat2_mean"], 0)


class Sniper(Base):
    def test_the_snipers_top_the_leaderboard_and_their_copies_fail(self):
        """(iii) SNIPE1 (in the create's own block) and SNIPE2 (2 s in) make money on every coin by their own P&L: the
        first part's leaderboard has them on top. SNIPE1 can never be copied (a bundle buy, before our first look),
        SNIPE2's copies fill after its round trip is over and lose the costs: no combination passes."""
        rep = run(World(n=200, hours=40.0, seed=6, sniper=True).write(self.folder("w")))
        lb = rep["leaderboard"]["wallets"]
        self.assertEqual(sorted(r["wallet"] for r in lb[:2]), ["SNIPE1", "SNIPE2"])
        by = {r["wallet"]: r for r in lb}
        self.assertGreater(by["SNIPE1"]["sol"], 5)
        self.assertGreater(by["SNIPE2"]["pct"], 10)
        self.assertEqual(by["SNIPE1"]["copyable"], 0)
        self.assertGreater(by["SNIPE2"]["copyable"], 30)
        self.assertLess(by["SNIPE2"]["copy_ws_mean"], -4)
        self.assertLess(by["SNIPE2"]["copy_h60_mean"], 0)
        self.assertEqual(rep["verdict"]["pass"], [])
        self.assertGreater(rep["wallets"]["bundlers"]["wallets"], 1)
        lb5 = next(r for r in rep["combos"] if r["key"] == "lb · top 5 · WS")
        self.assertIn("SNIPE2", lb5["wallets"])
        self.assertLess(lb5["held"]["mean"], 0)
        copy_ws = [r["wallet"] for r in rep["first_part_ranking"]["WS"][:5]]
        self.assertNotIn("SNIPE2", copy_ws)                               # the copy ranking never puts it on top
        tops = rep["leaderboard"]["trades"]
        self.assertTrue(any(t["copy_ws"] is None and "min delay" in (t["copy_note"] or "") for t in tops))


class Review(Base):
    """The review of the copy study (scratchpad qrev/p1 ... p15): each finding, fixed and kept fixed."""

    def test_one_coin_never_passes(self):
        """p1: five wallets look skilled on the first part; on the held-out part only ONE coin has them, PAIR0 and
        PAIR1 buying 8 times each into one pump. It used to PASS (16 copies, one hour: its hour SE 0, the bound
        +40 %): now the copier's book holds one copy a coin, a pass needs 10 coins in 6 hours, and no bound stands on
        one hour."""
        n, hours = 160, 32.0
        t0s = [START + int(i * hours * 3600.0 / n) for i in range(n)]
        split_at = min(t0s) + 0.7 * (max(t0s) + 1e-3 - min(t0s))
        held = [i for i, t in enumerate(t0s) if t >= split_at]
        one = held[len(held) // 2]
        coins = []
        for i, t0 in enumerate(t0s):
            rng = random.Random("p1:%d" % i)
            dev = "dev%04d" % i
            rows, later = noise_rows(rng, 300, dev)
            if t0 < split_at - 900:
                for p in range(5):
                    if rng.random() < 0.35:
                        a = rng.randint(20, 300) + 0.1 + p
                        later.append((a, "PAIR%d" % p, "buy", 0.5))
                        fol = ["follower%02d" % rng.randrange(40) for _ in range(10)]
                        later += [(a + 3.0 + 4.0 * k, f, "buy", 1.0) for k, f in enumerate(fol)]
                        later.append((a + 60.1, "PAIR%d" % p, "sell", "all"))
                        later += [(a + 70.0 + 3.5 * k, f, "sell", "all") for k, f in enumerate(fol)]
            elif i == one:
                a = 30.1
                for k in range(8):
                    later.append((a + 10.0 * k, "PAIR0", "buy", 0.3))
                    later.append((a + 10.0 * k + 0.5, "PAIR1", "buy", 0.3))
                fol = ["follower%02d" % (k % 40) for k in range(40)]
                later += [(a + 2.5 + 2.4 * k, f, "buy", 0.8) for k, f in enumerate(fol)]
                later.append((a + 130.0, "PAIR0", "sell", "all"))
                later.append((a + 131.0, "PAIR1", "sell", "all"))
                later += [(a + 140.0 + 2.0 * k, f, "sell", "all") for k, f in enumerate(fol)]
            later.sort(key=lambda r: r[0])
            coins.append(coin_lines("coin%04d" % i, t0, rows + later, dev))
        rep = run(write(self.folder("w"), coins))
        self.assertEqual(rep["verdict"]["pass"], [])
        for r in rep["combos"]:
            mints = [t["mint"] for t in r["trades"]]
            self.assertEqual(len(mints), len(set(mints)), r["key"])     # one copy a coin
            if (r["held"].get("hours") or 0) < 2:
                self.assertIsNone(r["held"].get("lower"), r["key"])
        h60 = next(r for r in rep["combos"] if r["key"] == "copy · top 5 · H60")
        self.assertFalse(h60["gates"]["held_out_coins"]["ok"])

    def test_a_hot_market_with_no_skill_never_passes(self):
        """p4b: no wallet has an edge, but every coin of both parts is hot: copying anyone beats the costs. It used to
        PASS 6 of 42 (one even did worse than a random coin at the same age): now random wallet sets, every wallet and
        a random coin at the same age are gates, and the verdict says the market did it, not the wallets."""
        rep = run(write(self.folder("w"), null_world(seed=1, hot=True)), boot=500, random_draws=200)
        self.assertEqual(rep["verdict"]["pass"], [])
        costs = [r for r in rep["combos"] if r["beats_costs"]]
        self.assertTrue(costs)                                          # the costs WERE beaten ...
        self.assertTrue(all(not all(r["gates"][k]["ok"] for k in cs.SKILL_GATES) for r in costs))   # ... by anyone
        self.assertTrue(any(w.startswith("beats costs, but so does copying anyone: the market, not the wallets")
                            for w in rep["verdict"]["why"]), rep["verdict"]["why"])

    def test_the_fair_null_world_gives_no_false_pass(self):
        """p2b / p2d: the tests' own no-skill world could not fail (every copy lost about 9 %). On a fair one (pumps
        nobody can time, heavy tails, repeat buyers; the first part's best wallets clearly up by luck), over 12 seeds:
        at most one run with a pass."""
        passed, lucky = 0, 0
        for seed in range(12):
            rep = run(write(self.folder("n%d" % seed), null_world(seed=1000 + seed)))
            passed += 1 if rep["verdict"]["pass"] else 0
            ws5 = next(r for r in rep["combos"] if r["key"] == "copy · top 5 · WS")
            lucky += 1 if (ws5["first"].get("mean") or -1) > 0 else 0
        self.assertLessEqual(passed, 1)
        self.assertGreaterEqual(lucky, 3)                               # the world can mislead: luck looks like skill

    def test_the_copies_are_a_book_the_bot_could_hold(self):
        """p10: up to 12 copies of one coin were open at once (22-50 % of them beside another of the same coin): the
        book is now one copy a coin, at most max_open (config.json's 8) at once, first come first served."""
        rep = run(World(n=200, hours=40.0, seed=4, skilled=True).write(self.folder("w")))
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        self.assertEqual(rep["settings"]["max_open"], cfg["max_open"])
        for r in rep["combos"]:
            mints = [t["mint"] for t in r["trades"]]
            self.assertEqual(len(mints), len(set(mints)), r["key"])
            self.assertLessEqual(r["held"]["n"], r["held_every_copy"]["n"])
        big = next(r for r in rep["combos"] if r["key"] == "copy · top 100 · H60")
        self.assertGreater(big["book_left_out"].get("same coin", 0), 0)
        T = collections.namedtuple("T", "cv dec exit buy")
        got, left = cs.copier_book([T(1, 0.0, 50.0, 1), T(1, 10.0, 60.0, 2), T(2, 20.0, 30.0, 3), T(3, 25.0, 90.0, 4),
                                    T(4, 40.0, 80.0, 5), T(5, 55.0, 70.0, 6)], 2)
        self.assertEqual([t.buy for t in got], [1, 3, 5, 6])           # 2: its coin held; 4: two open (1 and 3)
        self.assertEqual(left, {"same coin": 1, "book full": 1})

    def test_a_buy_with_unknown_reserves_is_never_filled_before_its_impact(self):
        """p5: X's 4 SOL buy decoded by the balances fallback (no reserves): its copy was filled on the state BEFORE
        it (+17.6 % instead of -8.2 %: look-ahead). The coin's curve now ends at that trade: X's buy is not copyable,
        nothing fills or exits past it."""
        rows = [(0.0, "dev", "buy", 1.0), (5.0, "X", "buy", 4.0), (20.0, "Y", "buy", 0.2), (200.0, "X", "sell", "all")]
        lines, summ = coin_lines("fb", START, rows, "dev")
        lines[1].update(vsol=None, vtok=None, rsol=None, path="fallback")
        chains, counts, _ = cs.load(write(self.folder("t"), [(lines, summ)]))
        cv = chains[0]
        self.assertEqual((cv.cut, cv.end_t), ("a trade with no reserves (fallback)", lines[1]["t"]))
        self.assertTrue(cv.cut_short())
        self.assertEqual(counts["partial_why"], {"a trade with no reserves": 1})
        buys, n = cs.buys_of(chains, 2.0, 1.5)
        self.assertEqual({b.wallet: b.why for b in buys}["X"], "its curve after it unknown")
        self.assertFalse(any(b.copyable for b in buys))
        lines[1]["path"] = "fallback"                                  # with reserves, a fallback is still not believed
        lines[1].update(vsol=35.0, vtok=1.073e9 * 30 / 35.0, rsol=5.0)
        chains, _, _ = cs.load(write(self.folder("t2"), [(lines, summ)]))
        self.assertEqual(chains[0].cut, "a trade with no reserves (fallback)")

    def test_cut_or_dropped_coins_are_said_and_a_cut_window_end_is_blind(self):
        """p7: 10 % of the coins dropped (busy after the window) and 30 % cut at 60 s by the transaction cap: the verdict
        says so by reason, and a copy that ends at a cut is blind (pess at x0.7, the blind_share gate), never exact."""
        w = World(n=160, hours=32.0, seed=3, skilled=True)
        rng = random.Random(1)
        coins = []
        for lines, s in w.coins:
            s = dict(s)
            u = rng.random()
            if u < 0.10:
                s.update(complete=False, why="pages: over 100 signature pages", covered_to=s["lo"])
                lines = []
            elif u < 0.40:
                cut = s["t0"] + 60.0
                s.update(complete=False, why="cap: 5000 transactions", covered_to=cut)
                lines = [x for x in lines if x["t"] < cut]
            coins.append((lines, s))
        rep = run(write(self.folder("w"), coins))
        self.assertIn("busy after the window", rep["data"]["unusable"])
        note = [x for x in rep["verdict"]["why"] if "dropped or cut short" in x]
        self.assertEqual(len(note), 1, rep["verdict"]["why"])
        self.assertIn("cap 4", note[0])
        self.assertIn("busy after the window", note[0])
        rows = [r for r in rep["combos"] if r["held"].get("n")]
        self.assertTrue(any((r["held"].get("blind_share") or 0) > 0 for r in rows))
        for r in rows:
            self.assertIn("blind_share", r["gates"])
            if (r["held"].get("blind_share") or 0) > cs.BLIND_MAX:
                self.assertFalse(r["passes"], r["key"])
        tr = st.Trade(0, START, START + 10, START + 11.5, START + 60, 10.0, 12.0, True, False, 10.0, "blind: window end")
        cut = cs._ctrade(tr, "w", 1, 10.0, cut=True)
        self.assertEqual((cut.blind, cut.wend, cut.why), (True, True, "window end (cut short: blind)"))
        self.assertAlmostEqual(cut.pess, (1.10 * 0.7 - 1) * 100)
        full = cs._ctrade(tr, "w", 1, 10.0, cut=False)
        self.assertEqual((full.blind, full.pess, full.why), (False, 10.0, "window end"))

    def test_a_modest_edge_is_found_and_no_edge_says_what_it_could_have_found(self):
        """p3: the planted skill was +48 % a copy. At followers of 0.5 SOL (about +13-16 % a copy) a combination with
        the skilled wallets still passes; at 0.15 SOL (no edge left, about -4 %) none does, and the verdict says the
        smallest edge these data could have shown (z x SE), above the planted mean: too little data, not proof."""
        rep = run(World(n=200, hours=40.0, seed=5, skilled=True, follow_sol=0.5).write(self.folder("a")))
        self.assertTrue(rep["verdict"]["pass"], rep["verdict"])
        ws5 = next(r for r in rep["combos"] if r["key"] == "copy · top 5 · WS")
        self.assertTrue(ws5["passes"], {k: v for k, v in ws5["gates"].items() if not v["ok"]})
        self.assertLess(ws5["held"]["mean"], 25)
        self.assertGreater(ws5["held"]["mde"], 0)
        rep = run(World(n=200, hours=40.0, seed=5, skilled=True, follow_sol=0.15).write(self.folder("b")))
        self.assertEqual(rep["verdict"]["pass"], [])
        ws5 = next(r for r in rep["combos"] if r["key"] == "copy · top 5 · WS")
        note = [x for x in rep["verdict"]["why"] if x.startswith("the smallest edge these data could have shown: +")]
        self.assertEqual(len(note), 1, rep["verdict"]["why"])
        mde = float(note[0].split("+")[1].split(" %")[0])
        self.assertGreater(mde, ws5["held"]["mean"])
        self.assertTrue(all("mde" in r["held"] and "n_for_5pct" in r["held"] for r in rep["combos"]))

    def test_the_latency_trap_the_copier_is_the_exit_liquidity(self):
        """p6: SNIPE2's copies at 1.5 s fill after its whole round trip, on the pre-snipe price: the copy loses about
        the round trip's cost and no more ("too late, nothing left"). With bots that pump past our fill and dump
        after it, the copier buys their top: it loses at least 3 x the costs."""
        rep = run(World(n=200, hours=40.0, seed=6, sniper=True).write(self.folder("a")))
        rt = rep["costs"]["round_trip"][0]["total_pct"]                 # at vsol 32: the snipers' price
        by = {r["wallet"]: r for r in rep["leaderboard"]["wallets"]}
        self.assertLess(abs(by["SNIPE2"]["copy_ws_mean"] - rt), 1.0)
        rep = run(World(n=200, hours=40.0, seed=6, sniper=True, sniper_bots="late").write(self.folder("b")))
        by = {r["wallet"]: r for r in rep["leaderboard"]["wallets"]}
        self.assertGreater(by["SNIPE2"]["pct"], 10)                      # it still made money by its own P&L
        self.assertLess(by["SNIPE2"]["copy_ws_mean"], 3 * rt)
        self.assertLess(by["SNIPE2"]["copy_h60_mean"], 3 * rt)
        self.assertEqual(rep["verdict"]["pass"], [])

    def test_the_ranking_counts_coins_not_buys(self):
        """p8: REP buys 25 times into one lucky first-part pump and once on 5 losing coins: it ranked first (n 30, a
        tight SE). Ranked on its first copyable buy of each coin: 6 coins, no longer on top."""
        n, hours = 160, 32.0
        coins = []
        for i in range(n):
            t0 = START + int(i * hours * 3600.0 / n)
            rng = random.Random("p8:%d" % i)
            dev = "dev%04d" % i
            rows, later = noise_rows(rng, 300, dev)
            if i == 10:
                later += [(20.1 + 2.0 * k, "REP", "buy", 0.05) for k in range(25)]
                later += [(25.0 + 2.5 * k, "pump%02d" % k, "buy", 1.0) for k in range(30)]
                later.append((110.0, "REP", "sell", "all"))
                later += [(150.0 + 2 * k, "pump%02d" % k, "sell", "all") for k in range(30)]
            elif i in (20, 30, 40, 50, 60):
                later.append((100.1, "REP", "buy", 0.1))
                later.append((140.1, "REP", "sell", "all"))
            later.sort(key=lambda r: r[0])
            coins.append(coin_lines("coin%04d" % i, t0, rows + later, dev))
        rep = run(write(self.folder("w"), coins))
        for ex in ("WS", "H60"):
            rank = rep["first_part_ranking"][ex]
            self.assertNotEqual(rank[0]["wallet"], "REP", ex)
            rep_row = next((r for r in rank if r["wallet"] == "REP"), None)
            if rep_row is not None:
                self.assertEqual(rep_row["n"], 6)

    def test_a_bundle_is_never_copyable_whatever_the_clocks(self):
        """p11: with the tape's t0 3 s early against the chain (a feed or runner clock off), a buy in the create's own
        slot looked 3 s old: copyable. Now a bundle never is, and the min delay holds on the chain's clock too."""
        rows = [(0.0, "dev", "buy", 1.0), (0.0, "BUNDLE", "buy", 2.0), (1.0, "early", "buy", 0.2), (20.0, "x", "buy", 0.3)]
        lines, summ = coin_lines("bc", START, rows, "dev")
        summ = dict(summ, t0=float(START - 3), lo=START - 123.0, hi=START + 597.0, create_t=float(START))
        chains, _, _ = cs.load(write(self.folder("t"), [(lines, summ)]))
        buys, n = cs.buys_of(chains, 2.0, 1.5)
        why = {b.wallet: b.why for b in buys}
        self.assertEqual((why["BUNDLE"], why["early"], why["x"]), ("in the create's own slot", "before the min delay",
                                                                    None))
        self.assertEqual(n["in the create's own slot"], 1)

    def test_every_earlier_look_widens_the_bound(self):
        """p13: each workflow run is another look at held-out data. The report says its look (the held-out coins and
        the settings); the next run, given the earlier reports (--looks), counts their combinations into Bonferroni;
        the same data judged the same way again is not a new look."""
        folder = World(n=120, hours=30.0, seed=8).write(self.folder("w"))
        r1 = run(folder)
        self.assertEqual((r1["looks"]["earlier"], r1["looks"]["bonferroni_m"]), (0, 42))
        looks = self.folder("looks/111")
        with open(os.path.join(looks, "copystudy.json"), "w") as fh:
            json.dump(st.json_safe(r1), fh)
        self.assertEqual(run(folder, looks_dir=self.folder("looks"))["looks"]["earlier"], 0)   # the same look again
        other = dict(r1["look"], id="0123456789abcdef")
        with open(os.path.join(self.folder("looks/222"), "copystudy.json"), "w") as fh:
            json.dump({"look": other}, fh)
        with open(os.path.join(self.folder("looks/333"), "copystudy.json"), "w") as fh:
            fh.write("{broken")
        r3 = run(folder, looks_dir=self.folder("looks"))
        self.assertEqual((r3["looks"]["earlier"], r3["looks"]["bonferroni_m"]), (1, 84))
        self.assertAlmostEqual(r3["tried"]["z"], st.zq(1 - 0.025 / 84), places=3)
        self.assertGreater(r3["tried"]["z"], r1["tried"]["z"])
        self.assertTrue(any("1 earlier look at held-out data" in x for x in r3["verdict"]["why"]))

    def test_the_universe_says_whom_the_sample_can_judge(self):
        """p14: sampling coins favours busy wallets; the report says how many of the wallets that bought could be judged
        at all, and the share of the watched coins fetched."""
        rep = run(World(n=120, hours=30.0, seed=8).write(self.folder("w")))
        u = rep["universe"]
        self.assertEqual((u["coins_fetched"], u["eligible"]), (120, rep["selection"]["copy_pool"]))
        self.assertGreater(u["buyers"], u["eligible"])
        self.assertLess(u["eligible_share"], 1.0)
        self.assertIn("Sampling coins", " ".join(rep["limits"]))

    def test_the_docstring_states_the_engines_round_trip(self):
        """p12: the module's doc said about -6.6 %; study.Costs gives about -9.2 % at vsol 40 and SOL $200."""
        self.assertNotIn("-6.6 %", cs.__doc__)
        self.assertIn("-9.2 %", cs.__doc__)
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        self.assertAlmostEqual(st.Costs(cfg, 8.5).round_trip(40.0, 200.0)["total_pct"], -9.2, delta=0.1)


class CommandLine(Base):
    def setUp(self):
        super().setUp()
        env = unittest.mock.patch.dict(os.environ)      # main() turns MEMEBOT_REC / LIVE / FEEDS off for its process:
        env.start()                                     # never for the tests that run after this one
        self.addCleanup(env.stop)

    def test_the_cli_end_to_end_with_tapes(self):
        w = World(n=60, hours=12.0, seed=8)
        trades = w.write(self.folder("trades"))
        tapes = self.folder("tapes/1-1")
        with open(os.path.join(tapes, "2026-11-26T08.jsonl"), "w") as fh:
            fh.write(json.dumps({"k": "start", "t": START - 60, "v": 2, "cfg": {}}) + "\n")
            fh.write(json.dumps({"k": "sol", "t": START - 59, "usd": 150.0}) + "\n")
            for lines, s in w.coins[:10]:
                fh.write(json.dumps({"k": "create", "t": s["t0"], "m": s["mint"], "symbol": "T", "name": "T",
                                     "creator": s["creator"], "bondingCurveKey": s["curve"], "pool": "pump",
                                     "is_mayhem_mode": False, "_rx": s["t0"]}) + "\n")
        out_json = os.path.join(self.dir, "c.json")
        md = os.path.join(self.dir, "s.md")
        with open(md, "w") as fh:
            fh.write("# earlier steps\n")
        said = []
        with contextlib.redirect_stderr(io.StringIO()):
            code = cs.main(["--trades", trades, "--tapes", os.path.join(self.dir, "tapes"), "--out", out_json,
                            "--md", md, "--boot", "100", "--random-sets", "20", "--min-trades", "3"], out=said.append)
        self.assertEqual(code, 0)
        with open(out_json) as fh:
            rep = json.load(fh)
        for k in ("settings", "data", "coins", "wallets", "costs", "tried", "combos", "baselines", "leaderboard",
                  "first_part_ranking", "selection", "verdict", "limits"):
            self.assertIn(k, rep)
        self.assertEqual(rep["coins"]["on_tape"], 10)
        self.assertEqual(rep["settings"]["sol_from"], {"tape": 60})
        with open(md) as fh:
            text = fh.read()
        self.assertTrue(text.startswith("# earlier steps\n## Copy-trading study"))
        self.assertEqual(said, [rep["markdown"]])
        self.assertIn("**Verdict: ", rep["markdown"])
        self.assertIn("h of coins (under 3 days)", rep["markdown"])
        for bad in (["--trades", trades, "--split", "0.99"], ["--trades", trades, "--ks", "x"],
                    ["--trades", trades, "--latency-s", "-1"], ["--split", "0.5"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                cs.main(bad, out=lambda s: None)
            self.assertEqual(cm.exception.code, 2, bad)

    def test_an_empty_folder_says_so(self):
        said = []
        with contextlib.redirect_stderr(io.StringIO()):
            cs.main(["--trades", self.folder("none"), "--out", os.path.join(self.dir, "e.json")], out=said.append)
        self.assertIn("no copy rule beats costs on held-out data", said[0])
        self.assertIn("nothing to judge", said[0])


if __name__ == "__main__":
    unittest.main()
