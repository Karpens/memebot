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
import time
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


def coin_lines(mint, t0, rows, creator, slot0=400000000, tag="t", window=600.0, complete=True, covered_to=None,
               slot_s=0.4):
    """wallets.py's lines for one coin: rows [(age, wallet, "buy", SOL) or (age, wallet, "sell", "all" | tokens)] in
    time order, on an integer curve (a sell of more than the wallet holds sells what it holds; nothing after the
    curve completes); the create's slot is slot0 (age 0), a slot every slot_s (0.4 s), blockTime the whole second;
    read under the cap of 200 (its "max_tx", as every fetch's summary says: wallets.fits_cap)."""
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
        line = {"k": "trade", "mint": mint, "sig": "%s-%d" % (mint, pos),
                "slot": slot0 + int(max(0.0, age) / slot_s),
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
            "fetched": "2026-11-30T00:00:00Z", "max_tx": 200}
    return out, summ


def tape_of(lines, mint, t0, slot0=400000000, start=0.5, until=300.0, poll=0.5, lag=0.3, clock=0.0, slot_s=0.4,
            end=True):
    """The bot's tape of one coin (memebot/recorder.py's "c" lines) from its chain trade lines (the truth): a poll
    every `poll` s from `start` to `until` after the create, each answered `lag` s later on a runner clock `clock` s
    off, with the slot running then (slot0 + age / slot_s) and the curve after every trade at or before that slot;
    change-only (the first reading, then each change); vs / rs in lamports, vt in base units, x 1 when complete; an
    "end" line ("watch") at `until`."""
    trades = sorted(lines, key=lambda x: (x["slot"], x["pos"], x["ix"]))
    out, i, last, k = [], 0, None, 0
    state = (30 * 10 ** 9, 1073 * 10 ** 12, 0, False)
    while start + k * poll <= until + 1e-9:
        age = start + k * poll
        s = slot0 + int(age / slot_s)                # the same slot arithmetic as coin_lines' trades
        while i < len(trades) and trades[i]["slot"] <= s:
            x = trades[i]
            state = (int(round(x["vsol"] * 1e9)), int(round(x["vtok"] * 1e6)), int(round(x["rsol"] * 1e9)),
                     bool(x.get("x")))
            i += 1
        if state != last:
            c = {"k": "c", "m": mint, "t": t0 + age + lag + clock, "s": s, "vs": state[0], "vt": state[1],
                 "rs": state[2]}
            if state[3]:
                c["x"] = 1
            out.append(c)
            last = state
        k += 1
    if end:
        out.append({"k": "end", "m": mint, "t": t0 + until + lag + clock + 0.01, "why": "watch"})
    return out


def write_tape(folder, lines, name="2026-11-26T08.jsonl"):
    """Tape lines into folder/name (a job's artifact folder), in time order."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "a", encoding="utf-8") as fh:
        for x in sorted(lines, key=lambda x: x["t"]):
            fh.write(json.dumps(x) + "\n")
    return folder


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
                s.update(complete=False, why="cap: 200 transactions", covered_to=cut)   # the study's N (--max-tx)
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

    def test_one_cap_for_every_coin(self):
        """The review's stats F4 / wallets W2 / tests F2 / workflow W7: the copier's rule "only buys among a coin's
        first N transactions" was not enforced: a coin read under a higher cap (complete with 1341 transactions at
        5000, or cut at 5000) was used whole next to coins cut at 200, its buys past the 200th copyable, and
        best_summary preferred an old 5000 run's budget cut (further) to a 200 run's cap. Now only the reads under
        the study's N count (wallets.fits_cap, as is_done), the others are left out and counted, and N is part of the
        look's identity."""
        rows = HAND_ROWS
        t = START

        def coin(mint, k, **kw):
            lines, summ = coin_lines(mint, t + 3600 * k, rows, "dev")
            cov = kw.pop("cov", None)
            if cov is not None:
                lines = [x for x in lines if x["t"] < t + 3600 * k + cov]
                summ.update(complete=False, covered_to=t + 3600 * k + cov)
            summ.update(kw)
            return lines, summ
        a = coin("capped", 0, cov=4.0, why="cap: 200 transactions", max_tx=200, txs=200)
        b = coin("old_small", 1)                                       # an older summary: no max_tx, 15 transactions
        del b[1]["max_tx"]
        c = coin("old_big", 2, txs=1341, max_tx=5000)                  # complete at 5000, past the 200th
        d1 = coin("twice", 3, cov=300.0, why="budget: time", max_tx=5000, txs=900, tag="r5000")
        d2 = coin("twice", 3, cov=4.0, why="cap: 200 transactions", max_tx=200, txs=200, tag="r200")
        e = coin("cut5000", 4, cov=300.0, why="cap: 5000 transactions", max_tx=5000, txs=5000)
        # study/R2: another cap's run is left out whole, never by its coins' activity (a budget cut before the 200th
        # and a summary with no max_tx, quiet, are another run's all the same)
        self.assertFalse(cs.wallets.fits_cap(dict(d1[1], txs=150), 200))
        self.assertFalse(cs.wallets.fits_cap(b[1], 200) or cs.wallets.fits_cap(b[1], 5000))
        folder = write(self.folder("caps"), [a, b, c, d1, e])
        write(folder, [d2], tag="run2")
        chains, counts, _ = cs.load(folder)
        self.assertEqual(sorted(cv.mint for cv in chains), ["capped", "twice"])
        self.assertEqual(counts["unusable"], {"fetched under another cap": 3})
        self.assertEqual((counts["max_tx"], counts["other_cap"], counts["caps"]), (200, 3, {"200": 2}))
        tw = next(cv for cv in chains if cv.mint == "twice")
        self.assertEqual(tw.end_t, START + 3 * 3600 + 4.0)               # the 200 run's read, not the further one
        self.assertEqual(cs.best_summary([d1[1], d2[1]])["why"], "budget: time")       # no N: as before
        self.assertEqual(cs.best_summary([d1[1], d2[1]], 200)["why"], "cap: 200 transactions")
        self.assertIsNone(cs.best_summary([c[1], e[1]], 200))
        # under 5000 the other coins: the same rule for every coin again
        chains5, counts5, _ = cs.load(folder, max_tx=5000)
        self.assertEqual(sorted(cv.mint for cv in chains5), ["cut5000", "old_big", "twice"])
        self.assertEqual(counts5["unusable"], {"fetched under another cap": 2})
        # without N (a library caller's choice): every coin, a buy at 300 s on the old_big coin copyable
        chains_all, _, _ = cs.load(folder, max_tx=None)
        buys, _ = cs.buys_of(chains_all, 2.0, 1.5)
        big = next(cv for cv in chains_all if cv.mint == "old_big").idx
        self.assertTrue(any(b.coin == big and b.copyable and b.age > 300 for b in buys))
        self.assertNotEqual(cs.look_id(["m"], {"max_tx": 200}), cs.look_id(["m"], {"max_tx": 5000}))
        # the audit: every id changed when N joined the keys; the doc said an uncontinued run kept its old one
        self.assertNotIn("keeps the id it had before", " ".join(cs.look_id.__doc__.split()))
        self.assertIn("Every id changed when N joined the keys", " ".join(cs.look_id.__doc__.split()))
        rep = run(folder)
        self.assertEqual(rep["settings"]["max_tx"], 200)
        self.assertIn("N 200: only buys among a coin's first 200 transactions, 3 coins read under another cap left "
                      "out", rep["markdown"])

    def test_another_caps_run_is_left_out_whole_never_by_its_coins_activity(self):
        """The review's study/R2: fits_cap kept a coin of another cap's run when it stayed under N transactions and
        dropped it when it was busier (complete with more, or cut at that cap), so the study left out exactly the busy
        coins of such a run and kept its quiet ones; that run is the older one, the first part of the create-time
        split, so selection ran on a part stripped of busy coins while the held-out part kept its capped busy ones.
        An older run at 5000 (20 coins in hours 0-10, every other one busy: complete with 1341 transactions) and a
        newer one at 200 (20 coins in hours 10-20, every other one cut at its cap): at N 200 the whole 5000 run is
        left out, quiet and busy alike, and the report says where those coins fall in the split."""
        old, new = [], []
        for i in range(20):
            rows = [(0.0, "dev", "buy", 1.0), (5.0, "A%d" % i, "buy", 0.3), (30.0, "B%d" % i, "buy", 0.4)]
            lines, s = coin_lines("old%02d" % i, START + i * 1800, rows, "dev")
            s.update(max_tx=5000, txs=1341 if i % 2 else 40)
            old.append((lines, s))
            t0 = START + 36000 + i * 1800
            lines, s = coin_lines("new%02d" % i, t0, rows, "dev")
            if i % 2:
                s.update(complete=False, covered_to=t0 + 40.0, why="cap: 200 transactions", txs=230)
                lines = [x for x in lines if x["t"] < t0 + 40.0]
            new.append((lines, s))
        folder = write(self.folder("runs"), old, tag="run5000")
        write(folder, new, tag="run200")
        self.assertFalse(cs.wallets.fits_cap(old[0][1], 200))           # a quiet coin of the 5000 run: its run's
        self.assertFalse(cs.wallets.is_done(old[0][1], 600, 120, 200))   # read again at 200 while in the pool
        chains, counts, _ = cs.load(folder, max_tx=200)
        self.assertEqual(sorted(cv.mint for cv in chains), ["new%02d" % i for i in range(20)])
        self.assertEqual((counts["other_cap"], counts["unusable"]), (20, {"fetched under another cap": 20}))
        rep = run(folder, split_frac=0.5, embargo_s=0.0)
        self.assertNotIn("other_cap_t0", rep["data"])                    # the create times stay out of the JSON
        self.assertEqual(rep["data"]["other_cap_by_part"], {"first": 20, "embargo": 0, "held": 0})
        self.assertIn("20 coins read under another cap left out (by their run, quiet and busy alike; created in the "
                      "first part 20, the embargo 0, the held-out part 0)", rep["markdown"])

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


HAND_ROWS = [(0.0, "dev", "buy", 1.0), (5.0, "A", "buy", 0.3), (40.0, "C", "buy", 0.2), (50.0, "B", "buy", 0.5),
             (55.0, "D", "buy", 0.3), (59.0, "C", "sell", "all"), (59.5, "F", "buy", 0.2),
             (70.0, "P1", "buy", 5.0), (75.0, "P2", "buy", 5.0), (80.0, "P3", "buy", 5.0), (90.0, "P4", "buy", 2.0),
             (150.0, "B", "sell", "all"), (200.0, "P1", "sell", "all"), (230.0, "P2", "sell", "all"),
             (400.0, "E", "buy", 0.3)]


def hour_name(t):
    """A tape file's name for the UTC hour of t (recorder.py's)."""
    return time.strftime("%Y-%m-%dT%H.jsonl", time.gmtime(t))


class TapeContinuation(Base):
    """A coin cut at 60 s by the transaction cap (covered_to), continued on the bot's tape of it (made from the full
    coin's trades: a poll every 0.5 s, change-only, its slot, answered 0.3 s later), against the same coin fetched
    whole: the joined curve is the chain's states at the tape's slots, the exits on it are the full coin's."""

    def setUp(self):
        super().setUp()
        self.cov = START + 60.0
        self.full, summ = coin_lines("cutme", START, HAND_ROWS, "dev")
        _, self.cut_summ = coin_lines("cutme", START, HAND_ROWS, "dev", complete=False, covered_to=self.cov)
        self.cut_summ["why"] = "cap: 200 transactions"
        self.cut_lines = [x for x in self.full if x["t"] < self.cov]
        self.trades = write(self.folder("cut"), [(self.cut_lines, self.cut_summ)])
        self.fchains, _, _ = cs.load(write(self.folder("full"), [(self.full, summ)]))
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        self.sim = st.Sim(st.Costs(cfg, 8.5), 1.5, 1.5, 0.0, "at", 1.0, 1.0, cs.INF)
        self.fixed = cs.fixed_policies(cfg)

    def tapes(self, name, lines, system=()):
        folder = self.folder(name)
        write_tape(os.path.join(folder, "job1"), list(lines) + list(system))
        return folder

    def load(self, tape_lines=None, system=(), name="tapes"):
        """The cut coin with a tape folder of its own (`name`): tape_lines (the whole coin's tape by default) and
        system lines."""
        lines = tape_lines if tape_lines is not None else tape_of(self.full, "cutme", START)
        return cs.load(self.trades, self.tapes(name, lines, system))

    def truth_at(self, slot):
        """The full coin's curve after its last trade at or before slot (vsol, vtok)."""
        got = (30.0, 1.073e9)
        for x in sorted(self.full, key=lambda x: (x["slot"], x["pos"])):
            if x["slot"] <= slot:
                got = (x["vsol"], x["vtok"])
        return got

    def copy(self, cv, chains, w, ex, sim=None):
        buys, _ = cs.buys_of(chains, 2.0, 1.5)
        b = next(x for x in buys if x.wallet == w)
        if not b.copyable:
            return None, b.why
        return cs.copy_trade(cv, b, ex, sim or self.sim, self.fixed)

    def test_a_cut_coin_is_continued_by_slot_on_the_chains_clock(self):
        chains, counts, _ = self.load()
        cv = chains[0]
        plain = cs.load(self.trades)[0][0]
        self.assertTrue(cv.extended())
        self.assertEqual((cv.chain_end, cv.tape_j, cv.nj), (self.cov, plain.nj, plain.nj))
        self.assertEqual(cv.ts[:cv.nj], plain.ts)                         # the chain's own part untouched
        self.assertEqual(cv.vs[:cv.nj], plain.vs)
        s_last, t_last = cv.events[-1].slot, cv.events[-1].t
        self.assertEqual(s_last, self.cut_lines[-1]["slot"])
        self.assertTrue(all(s > s_last for s in cv.tape_slots))             # joined by slot: past the chain's last
        tape_ts = cv.ts[cv.tape_j:]
        self.assertEqual(tape_ts, sorted(tape_ts))
        self.assertGreater(tape_ts[0], max(self.cov, t_last))
        for j, s in zip(range(cv.tape_j, len(cv.ts)), cv.tape_slots):
            self.assertEqual((cv.vs[j], cv.vt[j]), self.truth_at(s))       # the chain's state at the tape's slot
            self.assertAlmostEqual(cv.ts[j], t_last + cv.ext["slot_s"] * (s - s_last), delta=0.002)
        self.assertEqual(len(tape_ts), 7)                                   # 70, 75, 80, 90, 150, 200, 230 s
        self.assertEqual(cv.ext["fit"], "fit")
        self.assertAlmostEqual(cv.ext["slot_s"], 0.4, delta=0.005)
        self.assertEqual(cv.ext["end_why"], "end watch")                    # the watch's end line (300 s)
        self.assertAlmostEqual(cv.end_t, START + 300.0, delta=0.5)
        self.assertTrue(cv.cut_short())                                     # still short of its 600 s window
        te = counts["tape_ext"]
        self.assertEqual((te["cut"], te["extended"], te["to_window_end"], te["joined"]), (1, 1, 0, 7))
        self.assertAlmostEqual(te["added_s_median"], 240.0, delta=0.5)
        # a runner clock 30 s off changes nothing: the join is by slot, the lines without one by the tape's lead
        moved = self.load(tape_of(self.full, "cutme", START, clock=30.0), name="tapes30")[0][0]
        self.assertEqual(moved.tape_slots, cv.tape_slots)
        for a, b in zip(moved.ts, cv.ts):
            self.assertAlmostEqual(a, b, places=6)
        self.assertAlmostEqual(moved.end_t, cv.end_t, places=6)
        self.assertAlmostEqual(moved.ext["lead_s"] - cv.ext["lead_s"], 30.0, places=6)

    def test_odd_readings_are_skipped_and_a_gap_a_lost_line_or_no_end_line_stops_it(self):
        tape = tape_of(self.full, "cutme", START)
        after90 = next(x for x in tape if x["s"] == 400000225)
        odd = [dict(after90, t=START + 100.3, s=400000250, vs=12 * 10 ** 9, rs=5 * 10 ** 9,
                    o="virtual SOL 12 is not 30 + real SOL 5 (off -23 SOL)"),        # the bot's verdict on the line
               dict(after90, t=START + 100.8, s=400000251),                          # back: the same state again
               dict(after90, t=START + 101.3, s=400000252, vs=after90["vs"] + 9 * 10 ** 9),  # no "o", still odd
               dict(after90, t=START + 101.8, s=400000253)]
        cv = self.load(tape + odd, name="odd")[0][0]
        self.assertEqual((cv.ext["odd"], cv.ext["unchanged"], cv.ext["joined"]), (2, 2, 7))
        for j, s in zip(range(cv.tape_j, len(cv.ts)), cv.tape_slots):
            self.assertEqual((cv.vs[j], cv.vt[j]), self.truth_at(s))       # never priced on an odd one
        # a gap line at 120 s: the tape's coverage ends there (its next reading is after the stretch it lost)
        gap = {"k": "gap", "m": "cutme", "t": START + 120.3}
        chains, _, _ = self.load(tape + [gap], name="gap")
        cv = chains[0]
        self.assertEqual(cv.ext["end_why"], "gap")
        self.assertAlmostEqual(cv.end_t, START + 120.1, delta=0.3)
        self.assertEqual(len(cv.ts) - cv.tape_j, 4)                         # 70, 75, 80, 90 s; not 150 s on
        tr, _ = self.copy(cv, chains, "B", "H60")
        self.assertEqual((tr.tape, tr.blind), ("exit", False))              # out at 113 s: before the gap
        tr, _ = self.copy(cv, chains, "B", "H180")
        self.assertEqual((tr.why, tr.blind, tr.exit), ("window end (cut short: blind)", True, cv.end_t))
        # lost lines between two heartbeats (hb "lost" grew, study.Market's hole): the same from the first of them
        system = [{"k": "start", "t": START - 60.0, "v": 2, "cfg": {}},
                  {"k": "hb", "t": START + 110.3, "lost": 0}, {"k": "hb", "t": START + 120.3, "lost": 3},
                  {"k": "stop", "t": START + 900.0}]
        cv = self.load(tape, system=system, name="lost")[0][0]
        self.assertEqual(cv.ext["end_why"], "tape hole")
        self.assertAlmostEqual(cv.end_t, START + 110.1, delta=0.3)
        # no end line: the tape vouches for nothing after its last reading (230 s)
        cv = self.load([x for x in tape if x["k"] != "end"], name="noend")[0][0]
        self.assertEqual(cv.ext["end_why"], "the last reading")
        self.assertAlmostEqual(cv.end_t, cv.ts[-1], delta=0.2)            # its t less the tape's lead
        self.assertAlmostEqual(cv.end_t, START + 230.0, delta=0.3)
        # an end line before the cut (the bot stopped watching at 50 s) and a later re-watch: not continued
        early = [x for x in tape if x["t"] < START + 50.5] + [{"k": "end", "m": "cutme", "t": START + 50.5,
                                                               "why": "watch"}] + \
            [x for x in tape if x["t"] > START + 100 and x["k"] == "c"]
        chains, counts, _ = self.load(early, name="early")
        self.assertFalse(chains[0].extended())
        self.assertEqual(chains[0].end_t, self.cov)
        self.assertEqual(counts["tape_ext"]["not_continued"], {"the tape's coverage ends at the cut": 1})

    def test_a_completion_on_the_tape_ends_the_curve(self):
        """x 1 on the tape after the cut: the curve completed there (sold into it at the haircut, the x0.85 gate)."""
        rows = [(0.0, "dev", "buy", 1.0), (50.0, "B", "buy", 0.5), (58.0, "D", "buy", 0.3), (100.0, "W", "buy", 90.0),
                (200.0, "Z", "buy", 1.0)]
        full, _ = coin_lines("fills", START, rows, "dev")
        self.assertTrue(full[-1].get("x"))                                  # the 90 SOL buy completed it
        _, summ = coin_lines("fills", START, rows, "dev", complete=False, covered_to=self.cov)
        summ["why"] = "cap: 200 transactions"
        trades = write(self.folder("c2"), [([x for x in full if x["t"] < self.cov], summ)])
        tapes = self.tapes("t2", tape_of(full, "fills", START))
        chains, counts, _ = cs.load(trades, tapes)
        cv = chains[0]
        self.assertTrue(cv.extended() and cv.ext["completed"])
        self.assertTrue(cv.cx[-1])
        self.assertFalse(any(cv.cx[:-1]))
        self.assertEqual(len(cv.ts) - cv.tape_j, 1)                         # nothing after the completion
        self.assertAlmostEqual(cv.ts[-1], START + 100.0, delta=0.5)
        tr, _ = self.copy(cv, chains, "B", "H300")
        self.assertEqual((tr.complete, tr.why, tr.tape), (True, "completed: sold into the last curve state", "exit"))
        tr85, _ = self.copy(cv, chains, "B", "H300", self.sim.but(haircut=0.85))
        self.assertLess(tr85.pnl, tr.pnl)
        self.assertEqual(counts["tape_ext"]["completed"], 1)

    def test_copies_exit_on_the_tape_part_as_on_the_whole_coin(self):
        chains, _, _ = self.load()
        cv, fv = chains[0], self.fchains[0]
        for w, ex, tape in (("B", "H60", "exit"), ("B", "X1", "exit"), ("D", "H30", "exit"), ("F", "H60", "fill")):
            tr, _ = self.copy(cv, chains, w, ex)
            full, _ = self.copy(fv, self.fchains, w, ex)
            self.assertEqual((tr.tape, tr.blind, tr.wend), (tape, False, False), (w, ex))
            self.assertAlmostEqual(tr.pnl, full.pnl, places=9, msg=(w, ex))
            self.assertEqual(tr.why, full.why)
            self.assertGreater(tr.exit, self.cov)
        tr, _ = self.copy(cv, chains, "B", "X1")
        self.assertEqual(tr.why, "take +10%")                               # on the tape's 70 s reading
        self.assertGreater(tr.pnl, 10)
        # without the tape the same copies end blind at the cut, and F's fill (61 s) is past the chain's coverage
        plain = cs.load(self.trades)
        tr, _ = self.copy(plain[0][0], plain[0], "B", "H60")
        self.assertEqual((tr.why, tr.blind, tr.exit, tr.tape), ("window end (cut short: blind)", True, self.cov, ""))
        self.assertEqual(self.copy(plain[0][0], plain[0], "F", "H60"), (None, "our fill past the window"))

    def test_ws_is_blind_past_covered_to(self):
        """The tape has no wallets: B's sell at 150 s is not seen, its WS copy ends blind at covered_to; C sold at 59 s
        (inside), its copy's sale (60.5 s) lands on the tape part, as on the whole coin; F's fill (61 s) cannot be
        followed out at all. The lb ranking values what is held at covered_to on the chain's state."""
        chains, _, _ = self.load()
        cv = chains[0]
        for ex in ("WS", "WS-10"):
            tr, _ = self.copy(cv, chains, "B", ex)
            self.assertEqual((tr.why, tr.blind, tr.exit, tr.tape),
                             ("window end (cut short: blind)", True, self.cov, ""))
            self.assertAlmostEqual(tr.pess, ((1 + tr.pnl / 100.0) * cs.BLIND_X - 1) * 100)
            tr, _ = self.copy(cv, chains, "C", ex)
            full, _ = self.copy(self.fchains[0], self.fchains, "C", ex)
            self.assertEqual((tr.why, tr.blind, tr.tape), ("the wallet sold", False, "exit"))
            self.assertAlmostEqual(tr.exit, START + 60.5)
            self.assertAlmostEqual(tr.pnl, full.pnl, places=9)
            self.assertEqual(self.copy(cv, chains, "F", ex), (None, "not polled at the fill"))
        plain = cs.load(self.trades)[0]
        for c in chains + plain:
            c.part = "first"
        fee = st.Costs(cs.bot.load_config(cs.bot.CONFIG), 8.5).fee_pct
        self.assertEqual(cs.raw_pnl(chains, fee), cs.raw_pnl(plain, fee))

    def test_no_tape_reading_lands_before_covered_to(self):
        """Readings at or before the chain's last slot (here made wrong on purpose) are never used; one past it whose
        slot would place it before covered_to goes 1 ms after covered_to (the chain knows every trade before it)."""
        tape = tape_of(self.full, "cutme", START)
        s_last = self.cut_lines[-1]["slot"]
        wrong = [dict(x, vs=x["vs"] + 2 * 10 ** 9, vt=int(30e9 * 1073e12 / (x["vs"] + 2 * 10 ** 9)),
                      rs=x["rs"] + 2 * 10 ** 9) if x["k"] == "c" and x["s"] <= s_last else x for x in tape]
        early = dict(next(x for x in tape if x["s"] == 400000175), t=START + 60.2, s=s_last + 1)
        chains, _, _ = self.load(wrong + [early], name="wrong")
        cv = chains[0]
        plain = cs.load(self.trades)[0][0]
        self.assertEqual((cv.ts[:cv.nj], cv.vs[:cv.nj], cv.vt[:cv.nj]), (plain.ts, plain.vs, plain.vt))
        self.assertTrue(all(s > s_last for s in cv.tape_slots))
        self.assertEqual(cv.tape_slots[0], s_last + 1)
        self.assertAlmostEqual(cv.ts[cv.tape_j], self.cov + 0.001, places=6)   # not at its slot's 59.8 s
        self.assertTrue(all(t > self.cov and t > cv.events[-1].t for t in cv.ts[cv.tape_j:]))

    def test_without_a_tape_nothing_changes(self):
        """No --tapes, a tape without this mint, or a coin that ran its window: exactly as before (blind at the cut)."""
        chains, counts, _ = cs.load(self.trades)
        cv = chains[0]
        self.assertFalse(cv.extended())
        self.assertEqual((cv.end_t, cv.chain_end, cv.tape_j, cv.nj), (self.cov, self.cov, None, len(cv.ts)))
        self.assertEqual(counts["tape_ext"]["not_continued"], {"no --tapes": 1})
        other = tape_of(self.full, "othermint", START)
        chains2, counts2, _ = self.load(other, name="other")
        self.assertFalse(chains2[0].extended())
        self.assertEqual((chains2[0].ts, chains2[0].vs, chains2[0].end_t), (cv.ts, cv.vs, cv.end_t))
        self.assertEqual(counts2["tape_ext"]["not_continued"], {"not on the tapes": 1})
        self.assertEqual(counts2["tape_ext"]["no_readings_after_cut"], 1)
        tr, _ = self.copy(chains2[0], chains2, "B", "H60")
        self.assertEqual((tr.why, tr.blind, tr.exit), ("window end (cut short: blind)", True, self.cov))
        # a coin that ran its window is never touched by its tape
        full_trades = write(self.folder("fullt"), [(self.full, coin_lines("cutme", START, HAND_ROWS, "dev")[1])])
        fv = cs.load(full_trades, self.tapes("ft", tape_of(self.full, "cutme", START)))[0][0]
        self.assertEqual((fv.ts, fv.end_t, fv.tape_j), (self.fchains[0].ts, self.fchains[0].end_t, None))
        # a whole study with a tape that has none of its coins: the same report, copy for copy
        w = World(n=80, hours=20.0, seed=11)
        coins = [(ls, dict(s, complete=False, why="cap: 200 transactions", covered_to=s["t0"] + 60.0)) if i % 3 == 0
                 else (ls, s) for i, (ls, s) in enumerate(w.coins)]
        coins = [([x for x in ls if x["t"] < s["covered_to"]], s) for ls, s in coins]
        folder = write(self.folder("w"), coins)
        r1 = run(folder)
        r2 = run(folder, tapes_dir=self.tapes("wt", tape_of(self.full, "othermint", START)))
        self.assertEqual(r1["combos"], r2["combos"])
        self.assertEqual(r1["baselines"], r2["baselines"])
        self.assertEqual(r1["look"]["id"], r2["look"]["id"])               # nothing continued: the same look
        self.assertEqual(r2["tape"]["not_continued"], {"not on the tapes": r2["tape"]["cut"]})

    def test_the_slot_time_is_fitted_per_coin(self):
        """Slots of 0.42 s: the fit finds it, and a reading 170 s past the cut lands within a second of its time (at
        0.4 s a slot it would be 8 s early). Too few readings: 0.4 s; a fit outside 0.3-0.6 s: 0.4 s."""
        full, _ = coin_lines("slow", START, HAND_ROWS, "dev", slot_s=0.42)
        _, summ = coin_lines("slow", START, HAND_ROWS, "dev", complete=False, covered_to=self.cov, slot_s=0.42)
        trades = write(self.folder("c3"), [([x for x in full if x["t"] < self.cov], summ)])
        cv = cs.load(trades, self.tapes("t3", tape_of(full, "slow", START, slot_s=0.42)))[0][0]
        self.assertEqual(cv.ext["fit"], "fit")
        self.assertAlmostEqual(cv.ext["slot_s"], 0.42, delta=0.003)
        last = max(range(cv.tape_j, len(cv.ts)), key=lambda j: cv.ts[j])
        self.assertAlmostEqual(cv.ts[last], START + 230.0, delta=1.0)        # P2's sell at 230 s
        rows = [(START + 0.5 * k, 400000000 + k) for k in range(4)]
        self.assertEqual(cs.slot_seconds(rows), (cs.SLOT_S, "default"))
        rows = [(START + 2.0 * k, 400000000 + 10 * k) for k in range(20)]    # 0.2 s a slot: not a slot time
        self.assertEqual(cs.slot_seconds(rows), (cs.SLOT_S, "off"))
        rows = [(START + 0.45 * k + (0.1 if k % 2 else 0.0), 400000000 + k) for k in range(200)]
        b, how = cs.slot_seconds(rows)
        self.assertEqual(how, "fit")
        self.assertAlmostEqual(b, 0.45, delta=0.001)

    def test_the_report_counts_the_tape_part(self):
        """A study whose coins are cut at 60 s by the cap: a quarter with no tape, a quarter watched to 180 s, the rest
        to the window's end. The report counts them, every combination says its copies on the tape part, the blind
        share falls, and the honest limits say what the tape and the cap are."""
        w = World(n=160, hours=32.0, seed=3, skilled=True)
        coins, tape, n = [], [], collections.Counter()
        for i, (ls, s) in enumerate(w.coins):
            if i % 5 >= 2:
                coins.append((ls, s))
                continue
            k = i // 5
            cut = s["t0"] + 60.0
            coins.append(([x for x in ls if x["t"] < cut], dict(s, complete=False, why="cap: 200 transactions",
                                                                covered_to=cut)))
            n["cut"] += 1
            if k % 4 == 0:
                n["none"] += 1
                continue
            until = 180.0 if k % 4 == 1 else 610.0
            n["180" if until < 600 else "600"] += 1
            tape += tape_of(ls, s["mint"], s["t0"], until=until)
        folder = write(self.folder("w"), coins)
        tapes = self.tapes("wt", tape)
        plain = run(folder)
        rep = run(folder, tapes_dir=tapes)
        tp = rep["tape"]
        self.assertEqual(tp["cut"], n["cut"])
        self.assertEqual(tp["not_continued"], {"not on the tapes": n["none"]})
        self.assertEqual(tp["extended"], n["180"] + n["600"])
        self.assertEqual(tp["to_window_end"], n["600"])
        self.assertGreaterEqual(tp["no_readings_after_cut"], n["none"])
        self.assertGreater(tp["added_s_median"], 100)
        self.assertEqual(rep["data"]["caps"], {"200": n["cut"]})
        self.assertTrue(any(r["tape_exit"] for r in rep["combos"]))
        for r in rep["combos"]:
            if (r["held"].get("n") or 0) <= 300:                          # every copy listed: the counts are theirs
                self.assertEqual(r["tape_fill"] + r["tape_exit"], sum(1 for t in r["trades"] if t["tape"]), r["key"])
        h60 = tp["copies"]["H60"]["held"]
        self.assertGreater(h60["exited_on_tape"], 0)
        self.assertLess(rep["baselines"]["all_wallets"]["H60"]["held"]["blind_share"],
                        plain["baselines"]["all_wallets"]["H60"]["held"]["blind_share"])
        self.assertEqual(plain["tape"]["not_continued"], {"no --tapes": n["cut"]})
        self.assertNotEqual(rep["look"]["id"], plain["look"]["id"])        # the same coins judged another way
        self.assertIsNone(plain["settings"]["tape_sig"])
        md = rep["markdown"]
        self.assertIn("**Tape continuation**", md)
        self.assertIn("%d continued" % tp["extended"], md)
        self.assertIn("on the tape: fill / exit", md)
        self.assertIn("no --tapes given", plain["markdown"])
        limits = " ".join(rep["limits"])
        for phrase in ("first N transactions", "change-only poll", "WS past the cap is blind"):
            self.assertIn(phrase, limits)
        for phrase in ("THE TAPE CONTINUATION", "JOINED BY SLOT", "WS past the cap is blind"):
            self.assertIn(phrase, cs.__doc__)
        self.assertTrue(any("continued on the bot's tape" in x for x in rep["verdict"]["why"]), rep["verdict"]["why"])


    # ---- the review of the tape continuation: the parts treated alike when the oldest coins' tapes are gone, the tape
    # part's fills on the next poll, the flat case's reference reading, the planned window's clip, and the branches of
    # extend_chain no test pinned

    def cut_coin(self, mint, t0, rows, cov_s, name=None):
        """A coin of rows cut at cov_s by the cap -> (its full lines, the trades folder of its cut part)."""
        full, _ = coin_lines(mint, t0, rows, "dev")
        _, summ = coin_lines(mint, t0, rows, "dev", complete=False, covered_to=t0 + cov_s)
        summ["why"] = "cap: 200 transactions"
        trades = write(self.folder(name or mint), [([x for x in full if x["t"] < t0 + cov_s], summ)])
        return full, trades

    def test_the_coins_older_than_the_tapes_are_left_out_of_both_parts(self):
        """The review's stats F1 / wallets W4 / workflow W2 / tests F1: the trades are kept 30 days and pile up across
        a chain, the tapes are a sliding window, so the coins whose tape is gone are always the oldest, all in the
        first part: their cut coins ended blind at covered_to while the held-out ones were continued. Ten coins 10 h
        apart, all cut at 60 s but one, the tapes only of the newest seven (one file an hour, as the recorder's): the
        three older ones are left out of both parts (the uncut one too: never only the cut ones), counted; every cut
        coin left is continued, in both parts."""
        coins, tape_dir = [], self.folder("hours")
        for i in range(10):
            t0 = START + 36000 * i
            full, s = coin_lines("old%d" % i, t0, HAND_ROWS, "dev")
            if i != 1:
                s = dict(s, complete=False, why="cap: 200 transactions", covered_to=t0 + 60.0)
                full_cut = [x for x in full if x["t"] < t0 + 60.0]
            else:
                full_cut = full
            coins.append((full_cut, s))
            if i >= 3:
                write_tape(os.path.join(tape_dir, "job%d" % i), tape_of(full, "old%d" % i, t0), name=hour_name(t0))
        trades = write(self.folder("t10"), coins)
        chains, counts, _ = cs.load(trades, tape_dir)
        self.assertEqual(sorted(cv.mint for cv in chains), ["old%d" % i for i in range(3, 10)])
        self.assertEqual(counts["unusable"], {"created before the downloaded tapes": 3})
        self.assertEqual((counts["before_tapes"], counts["tapes_from"]), (3, st.iso(START + 3 * 36000)))
        cs.split(chains, 0.7, 900.0)
        bp = cs.tape_by_part(chains)
        self.assertEqual(sorted(bp), ["first", "held"])
        for part, v in bp.items():
            self.assertEqual((v["cut"], v["continued"], v["not_continued"]), (v["cut"], v["cut"], {}), part)
        self.assertTrue(all(cv.extended() for cv in chains))
        rep = run(trades, tapes_dir=tape_dir)
        self.assertEqual(rep["tape"]["by_part"], bp)
        self.assertIn("3 created before the downloaded tapes start", rep["markdown"])
        self.assertIn("by part (cut / continued / not: why): first", rep["markdown"])
        # without tapes nothing is left out (the filter is the tapes' own start)
        self.assertEqual(len(cs.load(trades)[0]), 10)
        # the earliest job's own "start" line: a job that started at 30:20 h wrote its 30 h file from then on
        t3 = START + 3 * 36000
        self.assertEqual(cs.tapes_start(tape_dir, [{"k": "start", "t": t3 + 1200.0}, {"k": "hb", "t": t3}]),
                         t3 + 1200.0)
        self.assertEqual(cs.tapes_start(tape_dir, [{"k": "start", "t": t3 - 99.0}]), t3)
        self.assertIsNone(cs.tapes_start(self.folder("empty")))

    def test_fills_and_sales_on_the_tape_part_are_priced_on_the_worse_reading(self):
        """The review's stats F2: a busy coin bought 0.4 SOL every 0.1 s from 2 s to 30 s, cut by the cap at 10 s and
        continued on its 0.5 s change-only tape, against the same coin fetched whole. The copies of the buys at
        8.5-10 s fill on the tape part during the rise; on the reading before the order (the chain's "at") they
        were cheaper than the truth (+180.6 % against +174.9 % at H30). The study's fill rule ("join": from
        chain_end on the worse of the reading before the order and the next one, a buy the dearer) is never above
        the whole chain's on a rising curve."""
        rows = [(0.0, "dev", "buy", 1.0)] + [(round(2.0 + 0.1 * k, 3), "W%d" % k, "buy", 0.4) for k in range(280)]
        rows.append((300.0, "Z", "buy", 0.01))
        full, trades = self.cut_coin("busy", START, rows, 10.0)
        whole, _ = coin_lines("busy", START, rows, "dev")
        _, summ = coin_lines("busy", START, rows, "dev")
        fch = cs.load(write(self.folder("bw"), [(whole, summ)]), max_tx=None)[0]   # the truth (282 transactions)
        cch = cs.load(trades, self.tapes("bt", tape_of(full, "busy", START, until=600.0)))[0]
        self.assertTrue(cch[0].extended())
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        sim = cs.base_sim(st.Costs(cfg, 8.5), 1.5, cfg)
        self.assertEqual((sim.mode, sim.poll_s), ("join", 1.0))

        def mean_h30(chains, sm):
            got = []
            for b in cs.buys_of(chains, 2.0, 1.5)[0]:
                if b.copyable and 8.5 <= b.age < 10.0:
                    tr, _ = cs.copy_trade(chains[0], b, "H30", sm, self.fixed)
                    got.append(tr)
            return got
        truth, tape, stale = mean_h30(fch, sim), mean_h30(cch, sim), mean_h30(cch, sim.but(mode="at"))
        self.assertEqual((len(truth), len(tape)), (12, 12))
        self.assertTrue(all(t.tape == "fill" for t in tape))
        avg = lambda ts: sum(t.pnl for t in ts) / len(ts)
        self.assertGreater(avg(stale), avg(truth) + 3.0)                   # the stale reading: optimistic
        self.assertLessEqual(avg(tape), avg(truth) + 1e-9)                  # the next poll: never above the truth
        for a, b in zip(tape, truth):
            self.assertLessEqual(a.pnl, b.pnl + 1e-9)
        # pump then dump (the review's v2/sale.py): 0.15 SOL buys every 0.1 s from 2 s to 30 s, the same wallets sell
        # every 0.1 s from 30 s; the copies of the 4-7 s buys fill on the chain's part, their H30 sale lands on the tape
        # part in the dump, where the reading before the sale is dearer than the truth (+19.3 % against +17.2 %)
        rows = [(0.0, "dev", "buy", 1.0)] + [(round(2.0 + 0.1 * k, 3), "W%d" % k, "buy", 0.15) for k in range(280)]
        rows += [(round(30.0 + 0.1 * k, 3), "W%d" % k, "sell", "all") for k in range(280)]
        full, trades = self.cut_coin("pd", START, rows, 10.0)
        fch = cs.load(write(self.folder("pw"), [coin_lines("pd", START, rows, "dev")]), max_tx=None)[0]
        cch = cs.load(trades, self.tapes("pt", tape_of(full, "pd", START, until=600.0)))[0]

        def h30(chains, sm):
            return [cs.copy_trade(chains[0], b, "H30", sm, self.fixed)[0] for b in cs.buys_of(chains, 2.0, 1.5)[0]
                    if b.copyable and 4.0 <= b.age < 7.0]
        truth, tape, stale = h30(fch, sim), h30(cch, sim), h30(cch, sim.but(mode="at"))
        self.assertEqual((len(truth), len(tape)), (30, 30))
        self.assertTrue(all(t.tape == "exit" for t in tape))               # filled on the chain, sold on the tape
        self.assertGreater(avg(stale), avg(truth) + 1.0)
        self.assertLessEqual(avg(tape), avg(truth) + 1e-9)

    def test_a_take_sold_into_a_rise_and_a_fill_in_a_dump_are_never_above_the_whole_coin(self):
        """The audit of the stats F2 fix: the tape's next reading alone ("next") is the safe side only for a buy in a
        rise and a sale in a dump. X1's +10 % take sells into a rise: on the next reading it sold dearer than the
        truth (cut+tape +29.7 % against +20.9 % on the whole coin, the sale alone +30.3 %); a fill in a dump on the
        next reading was cheaper (H30 -76.6 % against -78.1 %). "join" takes the worse of the two readings around
        the order for its side (a buy the dearer, a sale the cheaper): both at or below the whole coin."""
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        sim = cs.base_sim(st.Costs(cfg, 8.5), 1.5, cfg)
        avg = lambda ts: sum(t.pnl for t in ts) / len(ts)
        real = st.fill_index
        next_alone = unittest.mock.patch.object(st, "fill_index",              # the rule before: no side, "next"
                                                lambda cv, t, poll_s, mode="next", side=None: real(cv, t, poll_s, mode))

        def pair(mint, rows):
            full, trades = self.cut_coin(mint, START, rows, 10.0)
            fch = cs.load(write(self.folder(mint + "_w"), [coin_lines(mint, START, rows, "dev")]), max_tx=None)[0]
            cch = cs.load(trades, self.tapes(mint + "_t", tape_of(full, mint, START, until=600.0)))[0]
            self.assertTrue(cch[0].extended())
            return fch, cch

        def copies(chains, ex, sm, lo, hi):
            return [cs.copy_trade(chains[0], b, ex, sm, self.fixed)[0] for b in cs.buys_of(chains, 2.0, 1.5)[0]
                    if b.copyable and lo <= b.age < hi]
        rows = [(0.0, "dev", "buy", 1.0)] + [(round(2.0 + 0.1 * k, 3), "W%d" % k, "buy", 0.4) for k in range(280)]
        rows.append((300.0, "Z", "buy", 0.01))
        fch, cch = pair("rise", rows)
        truth, tape = copies(fch, "X1", sim, 8.5, 10.0), copies(cch, "X1", sim, 8.5, 10.0)
        self.assertEqual((len(truth), len(tape)), (12, 12))
        self.assertTrue(all(t.tape == "fill" and t.why.startswith("take") for t in tape), [t.why for t in tape])
        self.assertLessEqual(avg(tape), avg(truth) + 1e-9)                  # was +29.7 against +20.9
        with next_alone:
            nxt = copies(cch, "X1", sim, 8.5, 10.0)                         # the next reading alone: optimistic
        self.assertGreater(avg(nxt), avg(truth) + 3.0)
        # pump to 10.5 s, then the same wallets sell from 10.6 s: the copies of the 8-10 s buys fill on the tape part
        # in the dump
        rows = [(0.0, "dev", "buy", 1.0)] + [(round(2.0 + 0.1 * k, 3), "W%d" % k, "buy", 0.4) for k in range(86)]
        rows += [(round(10.6 + 0.1 * k, 3), "W%d" % k, "sell", "all") for k in range(86)]
        rows.append((300.0, "Z", "buy", 0.01))
        fch, cch = pair("dump", rows)
        truth, tape = copies(fch, "H30", sim, 8.0, 10.0), copies(cch, "H30", sim, 8.0, 10.0)
        self.assertEqual((len(truth), len(tape)), (20, 20))
        self.assertTrue(any(t.tape == "fill" for t in tape))
        self.assertLessEqual(avg(tape), avg(truth) + 1e-9)                  # was -76.6 against -78.1
        for a, b in zip(tape, truth):
            self.assertLessEqual(a.pnl, b.pnl + 1e-9)
        with next_alone:
            nxt = copies(cch, "H30", sim, 8.0, 10.0)
        self.assertGreater(avg(nxt), avg(truth) + 1.0)
        limits = " ".join(" ".join(cs.LIMITS).split())                   # the text called "next" the safe side
        self.assertNotIn("the conservative side", limits)
        self.assertIn("priced on the worse of the two readings around it", limits)

    def test_the_fast_path_is_study_simulate_under_the_join_rule(self):
        """fast_clock_exit is study.simulate for the clock-only exits under the study's own sim ("join") on a coin
        continued on its tape too: fills and clock sales on the tape part by the next poll."""
        chains, _, _ = self.load()
        cv = chains[0]
        self.assertTrue(cv.extended())
        cfg = cs.bot.load_config(cs.bot.CONFIG)
        base = cs.base_sim(st.Costs(cfg, 8.5), 1.5, cfg)
        rng = random.Random(9)
        checked, on_tape = 0, 0
        for _ in range(600):
            dec = START + rng.uniform(1.0, 320.0)
            sim = rng.choice((base, base.but(l_in=3.5, l_out=3.5), base.but(haircut=0.85)))
            if rng.random() < 0.5:
                h = rng.choice((0.0, 5.0, 30.0, 60.0, 300.0))
                pol, dl = st.Hold(h), (lambda tf, h=h: tf + h)
            else:
                ts = rng.choice((None, dec + 0.5, dec + rng.uniform(0, 200)))
                pol, dl = cs.WalletSell(ts), (lambda tf, ts=ts: cs.INF if ts is None else max(ts, tf))
            a, wa = cs.fast_clock_exit(cv, dec, dl, sim)
            b, wb = st.simulate(cv, cv.mk, dec, pol, sim)
            if a is None and wa is None:
                continue
            self.assertEqual(a is None, b is None, (wa, wb))
            if a is None:
                self.assertEqual(wa, wb)
                continue
            for f in ("fill", "exit", "pnl", "gross", "pess"):
                self.assertAlmostEqual(getattr(a, f), getattr(b, f), places=9, msg=(f, b.why))
            checked += 1
            on_tape += 1 if a.fill >= cv.chain_end or a.exit >= cv.chain_end else 0
        self.assertGreater(checked, 300)
        self.assertGreater(on_tape, 100)

    def test_a_flat_tape_whose_first_reading_of_the_last_trade_is_past_the_cut(self):
        """The review's tests F3: trades at 0, 5, 59.0 and 59.8 s, cut at 60 s; the tape first shows the 59.8 s trade
        at a slot placed just past covered_to, then nothing changes until its end line at 180 s. That reading was
        skipped as "unchanged" and the coin refused ("disagrees"), blind at the cut; it is the chain's last state:
        continued flat to the tape's end. A tape that never saw the 59.8 s trade is still refused."""
        rows = [(0.0, "dev", "buy", 1.0), (5.0, "A", "buy", 0.3), (59.0, "C", "buy", 0.2), (59.8, "B", "buy", 0.5)]
        full, trades = self.cut_coin("flat", START, rows, 60.0)
        chains, counts, _ = cs.load(trades, self.tapes("ft", tape_of(full, "flat", START, until=180.0)))
        cv = chains[0]
        self.assertTrue(cv.extended())
        self.assertAlmostEqual(cv.end_t, START + 180.0, delta=0.5)
        self.assertTrue(cv.ext["flat"])
        self.assertEqual((counts["tape_ext"]["flat"], counts["tape_ext"]["not_continued"]), (1, {}))
        no_b = [x for x in full if x["wallet"] != "B"]
        chains, counts, _ = cs.load(trades, self.tapes("fn", tape_of(no_b, "flat", START, until=180.0)))
        self.assertFalse(chains[0].extended())
        self.assertEqual(counts["tape_ext"]["not_continued"],
                         {"the tape's last reading before the cut disagrees with the chain": 1})
        # the audit's gap_then_b: the tape missed B, lost the coin at 65 s (a gap line), then read B's state at 70 s,
        # past its coverage: that reading never vouches for the stretch it did not watch (ref only up to the coverage's
        # end, q[0] <= u); without the bound the coin was continued flat to the gap, on a tape that missed a trade
        gapped = tape_of(no_b, "flat", START, until=180.0, end=False)
        b_state = tape_of(full, "flat", START, until=180.0, end=False)[-1]
        gapped += [{"k": "gap", "m": "flat", "t": START + 65.3}, dict(b_state, t=START + 70.3, s=400000000 + 175),
                   {"k": "end", "m": "flat", "t": START + 180.31, "why": "watch"}]
        chains, counts, _ = cs.load(trades, self.tapes("fg", gapped))
        self.assertFalse(chains[0].extended())
        self.assertEqual(chains[0].end_t, START + 60.0)
        self.assertEqual(counts["tape_ext"]["not_continued"],
                         {"the tape's last reading before the cut disagrees with the chain": 1})

    def test_the_tape_never_carries_a_coin_past_its_planned_window(self):
        """The review's tests F5: a coin cut at 410 s with a tape watched to 900 s and a trade at 650 s: its curve
        ends at its planned window (600 s), no state past it, E's H300 copy a "window end" there, exact."""
        rows = HAND_ROWS + [(650.0, "G", "buy", 1.0)]
        full, trades = self.cut_coin("late", START, rows, 410.0)
        tape = tape_of(full, "late", START, until=900.0)
        self.assertTrue(any(x["k"] == "c" and x["t"] > START + 600 for x in tape))
        chains, counts, _ = cs.load(trades, self.tapes("late_t", tape))
        cv = chains[0]
        self.assertTrue(cv.extended())
        self.assertEqual(cv.end_t, START + 600.0)
        self.assertTrue(all(t <= START + 600.0 for t in cv.ts))
        self.assertFalse(cv.cut_short())
        self.assertAlmostEqual(cv.ext["added_s"], 190.0, places=6)
        self.assertEqual(counts["tape_ext"]["to_window_end"], 1)
        tr, _ = self.copy(cv, chains, "E", "H300")
        self.assertEqual((tr.why, tr.blind, tr.wend, tr.exit), ("window end", False, True, START + 600.0))

    def test_an_end_complete_line_ends_the_curve_as_a_completion(self):
        """The review's tests F6 (1): no x 1 reading, but the recorder's "end" line "complete" at 101 s: the curve
        migrated there (sold into its last state at the haircut)."""
        tape = [x for x in tape_of(self.full, "cutme", START, until=100.0, end=False)]
        tape.append({"k": "end", "m": "cutme", "t": START + 101.0, "why": "complete"})
        chains, counts, _ = self.load(tape, name="endc")
        cv = chains[0]
        self.assertTrue(cv.extended() and cv.ext["completed"])
        self.assertEqual((cv.cx[-1], cv.tape_slots[-1], cv.ext["end_why"]), (True, None, "end complete"))
        self.assertAlmostEqual(cv.end_t, START + 100.7, delta=0.3)
        tr, _ = self.copy(cv, chains, "B", "H300")
        self.assertEqual(tr.why, "completed: sold into the last curve state")
        tr85, _ = self.copy(cv, chains, "B", "H300", self.sim.but(haircut=0.85))
        self.assertLess(tr85.pnl, tr.pnl)

    def test_an_odd_x1_reading_completes_only_when_complete_flag_believes_it(self):
        """The review's tests F6 (2): x 1 on an odd reading whose real SOL is 5 (newpairs.complete_flag: a migration
        leaves none, so no completion): odd, skipped, the curve goes on."""
        tape = tape_of(self.full, "cutme", START)
        r90 = next(x for x in tape if x["s"] == 400000225)
        bad = dict(r90, t=START + 95.3, s=400000237, vs=12 * 10 ** 9, rs=5 * 10 ** 9, x=1)   # odd: 12 is not 30 + 5
        cv = self.load(tape + [bad], name="oddx")[0][0]
        self.assertFalse(cv.ext["completed"])
        self.assertEqual(cv.ext["odd"], 1)
        self.assertFalse(any(cv.cx))
        self.assertEqual(len(cv.ts) - cv.tape_j, 7)

    def test_an_older_slot_re_seen_later_is_left_out(self):
        """The review's tests F6 (4): a reading of an earlier state re-seen later with an older slot (the poll and the
        socket race) is left out, never joined."""
        tape = tape_of(self.full, "cutme", START)
        r75 = next(x for x in tape if x["s"] == 400000187)
        cv = self.load(tape + [dict(r75, t=START + 101.0)], name="older")[0][0]
        self.assertEqual((cv.ext["older"], cv.ext["joined"]), (1, 7))
        for j, s in zip(range(cv.tape_j, len(cv.ts)), cv.tape_slots):
            self.assertEqual((cv.vs[j], cv.vt[j]), self.truth_at(s))

    def test_a_quiet_coin_is_vouched_for_by_its_reading_before_the_margin(self):
        """The review's tests F6 (5): trades at 0, 5 and 10 s, then nothing until 250 s, cut at 200 s: the tape's last
        reading inside the chain's coverage is at 10 s, long before the kept stretch (TAPE_MARGIN_S): kept as "pre",
        so the coin is continued (else "not watched at the cut")."""
        rows = [(0.0, "dev", "buy", 1.0), (5.0, "A", "buy", 0.3), (10.0, "B", "buy", 0.3), (250.0, "C", "buy", 2.0)]
        full, trades = self.cut_coin("quiet", START, rows, 200.0)
        chains, counts, _ = cs.load(trades, self.tapes("qt", tape_of(full, "quiet", START, until=400.0)))
        cv = chains[0]
        self.assertTrue(cv.extended(), counts["tape_ext"]["not_continued"])
        self.assertEqual(cv.ext["joined"], 1)
        self.assertAlmostEqual(cv.end_t, START + 400.0, delta=0.5)

    def test_a_tape_that_starts_after_the_cut_is_not_watched_at_the_cut(self):
        """The review's tests F6 (6): the tape's readings only from 69 s on: nothing vouches for the stretch from the
        cut to the first reading: not continued."""
        tape = [x for x in tape_of(self.full, "cutme", START) if x["t"] > START + 69.0]
        chains, counts, _ = self.load(tape, name="late69")
        self.assertFalse(chains[0].extended())
        self.assertEqual(counts["tape_ext"]["not_continued"], {"not watched at the cut": 1})

    def test_a_coin_cut_by_a_trade_with_no_reserves_is_never_continued(self):
        """The review's tests F6 (7): a trade with no reserves at 50 s (the balances fallback) ends the curve there
        (cv.cut): its curve after it is the chain's own later trades' and the tape's both: never continued."""
        lines = [dict(x) for x in self.cut_lines]
        k = next(i for i, x in enumerate(lines) if x["wallet"] == "B")
        lines[k].update(vsol=None, vtok=None, rsol=None, path="fallback")
        trades = write(self.folder("fb"), [(lines, self.cut_summ)])
        chains, counts, _ = cs.load(trades, self.tapes("fbt", tape_of(self.full, "cutme", START)))
        cv = chains[0]
        self.assertFalse(cv.extended())
        self.assertTrue(cv.cut.startswith("a trade with no reserves"))
        self.assertEqual((cv.end_t, cv.tape_j), (cv.events[k].t, None))
        self.assertEqual((counts["tape_ext"]["cut"], counts["tape_ext"]["no_reserves_cut"]), (0, 1))

    def test_the_matched_null_buys_a_coin_only_before_its_cap(self):
        """The review's study/R1: the tape continuation moves a continued coin's end_t past its covered_to, and the
        same-age null skipped a coin only past end_t: it bought held-out coins at ages past their cap, on the tape
        part, buys the copier's own rule ("only buys among a coin's first N transactions") can never make, while
        every copy's buy is before its own coin's covered_to. The suite's no-skill world (null_world hot), every coin
        cut at its 15th trade and continued on its tape to 700 s: every null entry (study.simulate inside
        matched_null) is before its coin's chain_end, and the null still trades. And by hand: a copy at 100 s
        against coins all capped at 60 s (continued to 300 s) has no null coin at all."""
        coins = null_world(n=120, hours=24.0, seed=5, hot=True)
        cut, tapes = [], []
        for lines, summ in coins:
            srt = sorted(lines, key=lambda x: (x["slot"], x["pos"]))
            later = [x for x in srt[15:] if x["t"] > srt[14]["t"]] if len(srt) > 15 else []
            tapes += tape_of(lines, summ["mint"], summ["t0"], until=700.0)
            if not later:
                cut.append((lines, summ))
                continue
            cov = later[0]["t"]
            cut.append(([x for x in lines if x["t"] < cov],
                        dict(summ, complete=False, covered_to=cov, why="cap: 200 transactions")))
        trades = write(self.folder("nullcut"), cut)
        by = collections.defaultdict(list)
        for x in tapes:
            by[hour_name(x["t"])].append(x)
        tdir = self.folder("nulltapes")
        for name, xs in by.items():
            write_tape(os.path.join(tdir, "job1"), xs, name=name)
        entries, inside = [], [False]
        mn, sim = cs.matched_null, st.simulate

        def null(*a, **kw):
            inside[0] = True
            try:
                return mn(*a, **kw)
            finally:
                inside[0] = False

        def spy(cv, mk, dec, *a, **kw):
            if inside[0]:
                entries.append((dec, cv.chain_end, cv.end_t))
            return sim(cv, mk, dec, *a, **kw)

        with unittest.mock.patch.object(cs, "matched_null", null), unittest.mock.patch.object(st, "simulate", spy):
            rep = cs.run(trades, tdir, boot=100, random_draws=20, seed=7, min_buys=3, min_trades=10)
        self.assertGreater(rep["tape"]["extended"], 100)
        self.assertGreater(len(entries), 50)
        self.assertTrue(any(e > c for _, c, e in entries))              # continued coins among them
        self.assertEqual([x for x in entries if x[0] >= x[1] - 1e-9], [])
        self.assertTrue(any((r["matched_coin"].get("n") or 0) > 0 for r in rep["combos"]))
        # by hand: the copy coin whole, two null coins capped at 60 s and continued on their tapes to 300 s
        rows = HAND_ROWS
        full_a, _ = coin_lines("whole", START, rows, "dev")
        _, summ_a = coin_lines("whole", START, rows, "dev")
        hand = [(full_a, summ_a)]
        tl = tape_of(full_a, "whole", START)
        for k, m in enumerate(("nulla", "nullb")):
            t0 = START + 600 * (k + 1)
            full, _ = coin_lines(m, t0, rows, "dev")
            _, summ = coin_lines(m, t0, rows, "dev", complete=False, covered_to=t0 + 60.0)
            summ["why"] = "cap: 200 transactions"
            hand.append(([x for x in full if x["t"] < t0 + 60.0], summ))
            tl += tape_of(full, m, t0)
        chains, _, _ = cs.load(write(self.folder("hand"), hand), self.tapes("handt", tl))
        by_m = {cv.mint: cv for cv in chains}
        self.assertTrue(by_m["nulla"].extended() and by_m["nullb"].extended())
        a = by_m["whole"]

        def copy_at(age):
            return cs.CTrade(a.idx, a.t0, a.t0 + age, a.t0 + age + 1.5, a.t0 + age + 31.5, 5.0, 5.0, False, False,
                             5.0, "hold", "W", 0, age, 30.0, False, "")

        self.assertEqual(cs.matched_null([copy_at(100.0)], "H30", chains, self.sim, self.fixed, 7, "k")["n"], 0)
        self.assertEqual(cs.matched_null([copy_at(30.0)], "H30", chains, self.sim, self.fixed, 7, "k")["n"], 1)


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
                    ["--trades", trades, "--latency-s", "-1"], ["--split", "0.5"],
                    ["--trades", trades, "--max-tx", "0"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                cs.main(bad, out=lambda s: None)
            self.assertEqual(cm.exception.code, 2, bad)

    def test_the_cli_judges_at_its_own_max_tx(self):
        """The audit of the workflow W7 fix: the workflow passes the run's max_tx to the study (--max-tx "${MAX_TX}"),
        and main() must hand it to run(): with only run()'s default, a dispatch with max_tx 500 fetched at 500 while
        the study judged at 200 and left every 500 read out as "another cap". One coin cut at 5000, one at 200: with
        --max-tx 5000 the 5000 one is used and the 200 one left out (other_cap 1), the report says N 5000; without the
        flag N is 200 and the other way round."""
        def coin(mint, k, cap):
            t0 = START + 3600 * k
            lines, summ = coin_lines(mint, t0, HAND_ROWS, "dev")
            summ.update(complete=False, covered_to=t0 + 60.0, why="cap: %d transactions" % cap, max_tx=cap)
            return [x for x in lines if x["t"] < t0 + 60.0], summ
        trades = write(self.folder("caps"), [coin("c5000", 0, 5000), coin("c200", 1, 200)])
        reps = {}
        for flag, n in ((["--max-tx", "5000"], 5000), ([], 200)):
            f = os.path.join(self.dir, "r%d.json" % n)
            with contextlib.redirect_stderr(io.StringIO()):
                code = cs.main(["--trades", trades, "--out", f, "--boot", "50", "--random-sets", "10"] + flag,
                               out=lambda s: None)
            self.assertEqual(code, 0)
            with open(f) as fh:
                reps[n] = json.load(fh)
        for n in (5000, 200):
            r = reps[n]
            self.assertEqual((r["settings"]["max_tx"], r["data"]["max_tx"]), (n, n))
            self.assertEqual((r["data"]["usable"], r["data"]["other_cap"]), (1, 1))
            self.assertEqual(r["data"]["caps"], {str(n): 1})                     # the coin used: the one cut at N
            self.assertEqual(r["data"]["unusable"], {"fetched under another cap": 1})
            self.assertIn("N %d: only buys among a coin's first %d transactions" % (n, n), r["markdown"])

    def test_an_empty_folder_says_so(self):
        said = []
        with contextlib.redirect_stderr(io.StringIO()):
            cs.main(["--trades", self.folder("none"), "--out", os.path.join(self.dir, "e.json")], out=said.append)
        self.assertIn("no copy rule beats costs on held-out data", said[0])
        self.assertIn("nothing to judge", said[0])


if __name__ == "__main__":
    unittest.main()
