"""memebot/wallets.py, the chain's trades for the copy-trading study: the TradeEvent decoder on synthetic transactions
built from the documented layout (the log path, the event-CPI path in both encodings and both tag byte orders, a
bundle of two trades, a failed transaction, a foreign program's fake event, garbage, a longer newer event, the same
event both ways), the balances fallback, the RPC client's manners (the rate limiter, 429 with and without Retry-After,
403, retries, the budgets) on a FAKE clock and a FAKE transport, the pagination back to the create on a made-up
ledger, resumability, the uniform sampling (never by outcome), pull, the command line and .github/workflows/wallets.yml.
Offline: nothing here talks to Solana or GitHub; every key, coin and trade is made up."""

import base64
import collections
import contextlib
import copy
import hashlib
import io
import json
import os
import random
import shutil
import tempfile
import unittest
import unittest.mock
import urllib.parse
import zipfile

from _load import ROOT, load

os.environ["MEMEBOT_LIVE"] = "0"
os.environ["MEMEBOT_FEEDS"] = "0"
w = load("memebot", "wallets")

PUMP = w.PUMP_PROGRAM
K_INT = 30 * 10 ** 9 * 1073 * 10 ** 12          # 30 SOL x 1.073 B tokens, lamports x base units
T0 = 1795680000                                  # 2026-11-26T08:00:00Z


def key(tag):
    """A made-up 32-byte account as base58 (deterministic per tag)."""
    return w.b58encode(hashlib.sha256(("key:" + str(tag)).encode()).digest())


class Curve(object):
    """A standard pump.fun curve in integer lamports and base units (vsol = 30 SOL + real SOL, k at least 30 x 1.073 B
    with the rounding up the program does)."""

    def __init__(self):
        self.vsol, self.vtok, self.rtok = 30 * 10 ** 9, 1073 * 10 ** 12, 7931 * 10 ** 11

    @property
    def rsol(self):
        return self.vsol - 30 * 10 ** 9

    def buy(self, lamports):
        v = self.vsol + lamports
        t = -(-K_INT // v)
        got = self.vtok - t
        self.vsol, self.vtok, self.rtok = v, t, self.rtok - got
        return lamports, got

    def sell(self, units):
        t = self.vtok + units
        v = -(-K_INT // t)
        sol = self.vsol - v
        self.vsol, self.vtok, self.rtok = v, t, self.rtok + units
        return sol, units


def event(mint, user, buy, sol, tok, c, ts=T0, extra=b""):
    return w.event_bytes(mint, sol, tok, buy, user, ts, c.vsol, c.vtok, c.rsol, c.rtok, extra)


def tx(events=(), mode="cpi", signer=None, slot=100, bt=T0, err=None, extra_keys=(), parsed=False, tag="le",
       logs_extra=(), meta_extra=None, router=None):
    """A getTransaction answer holding `events` (TradeEvent bytes) the way pump.fun emits them: mode "cpi" (inner
    instructions to the program, the event-CPI tag first), "log" ("Program data:" lines) or "both"."""
    signer = signer or key("signer")
    keys = [signer, key("curve"), PUMP] + list(extra_keys)
    logs = []
    if router:
        logs.append("Program %s invoke [1]" % router)
    logs.append("Program %s invoke [%d]" % (PUMP, 2 if router else 1))
    logs.append("Program log: Instruction: Buy")
    inner = []
    tagb = w.EVENT_CPI_TAG_LE if tag == "le" else w.EVENT_CPI_TAG
    for ev in events:
        if mode in ("log", "both"):
            logs.append("Program data: " + base64.b64encode(ev).decode())
        if mode in ("cpi", "both"):
            ins = {"accounts": [5], "data": w.b58encode(tagb + ev), "stackHeight": 2}
            if parsed:
                ins["programId"] = PUMP
            else:
                ins["programIdIndex"] = 2
            inner.append(ins)
    logs.append("Program %s consumed 41234 of 200000 compute units" % PUMP)
    logs.append("Program %s success" % PUMP)
    if router:
        logs.append("Program %s success" % router)
    logs += list(logs_extra)
    meta = {"err": err, "fee": 5000, "logMessages": logs, "innerInstructions": [{"index": 0, "instructions": inner}],
            "preBalances": [10 ** 10] * len(keys), "postBalances": [10 ** 10] * len(keys),
            "preTokenBalances": [], "postTokenBalances": []}
    meta.update(meta_extra or {})
    ak = [{"pubkey": k, "signer": i == 0, "writable": True, "source": "transaction"} for i, k in enumerate(keys)] \
        if parsed else keys
    return {"slot": slot, "blockTime": bt, "meta": meta, "transaction": {"signatures": ["x"], "message": {
        "accountKeys": ak, "instructions": []}}, "version": 0}


MINT = key("mint")


class Decoder(unittest.TestCase):
    def test_the_layout_and_its_constants(self):
        self.assertEqual(list(w.TRADE_DISC), [189, 219, 127, 211, 78, 230, 97, 238])   # sha256("event:TradeEvent")[:8]
        self.assertEqual(w.EVENT_CPI_TAG, hashlib.sha256(b"anchor:event").digest()[:8])
        self.assertEqual(w.EVENT_CPI_TAG_LE.hex(), "e445a52e51cb9a1d")                  # Anchor's u64, little-endian
        self.assertEqual(w.EVENT_LEN, 129)
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        p = w.parse_trade_event(event(MINT, key("u"), True, sol, tok, c, ts=T0 + 3))
        self.assertEqual((p["mint"], p["user"], p["sol"], p["tok"], p["buy"], p["ts"]), (MINT, key("u"), sol, tok, True,
                                                                                         T0 + 3))
        self.assertEqual((p["vsol"], p["vtok"], p["rsol"], p["rtok"]), (c.vsol, c.vtok, c.rsol, c.rtok))

    def test_the_log_path(self):
        c = Curve()
        sol, tok = c.buy(2 * 10 ** 9)
        d = w.decode_tx(tx([event(MINT, key("alice"), True, sol, tok, c)], mode="log"), MINT, key("curve"))
        self.assertEqual(d["kind"], "trade")
        (t,) = d["trades"]
        self.assertEqual((t["path"], t["wallet"], t["buy"]), ("event_log", key("alice"), True))
        self.assertAlmostEqual(t["sol"], 2.0)
        self.assertAlmostEqual(t["vsol"], 32.0)
        self.assertAlmostEqual(t["rsol"], 2.0)
        self.assertAlmostEqual(t["tokens"], tok / 1e6)
        self.assertIsNone(w.newpairs.curve_sane({"vsol": t["vsol"], "vtok": t["vtok"], "rsol": t["rsol"]}))

    def test_the_cpi_path_in_both_encodings_and_both_tag_orders(self):
        c = Curve()
        sol, tok = c.buy(5 * 10 ** 8)
        ev = event(MINT, key("bob"), True, sol, tok, c)
        for parsed in (False, True):
            for tag in ("le", "sha"):
                d = w.decode_tx(tx([ev], mode="cpi", parsed=parsed, tag=tag), MINT)
                self.assertEqual([x["path"] for x in d["trades"]], ["event_cpi"], (parsed, tag))
                self.assertEqual(d["trades"][0]["wallet"], key("bob"))
                self.assertEqual(dict(d["tags"]), {tag: 1})

    def test_v0_lookup_table_addresses_resolve_the_program(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        t = tx([event(MINT, key("carol"), True, sol, tok, c)], mode="cpi")
        t["transaction"]["message"]["accountKeys"] = [key("signer"), key("curve")]     # the program from a table
        t["meta"]["loadedAddresses"] = {"writable": [key("w1")], "readonly": [PUMP]}
        t["meta"]["innerInstructions"][0]["instructions"][0]["programIdIndex"] = 3
        self.assertEqual(w.account_keys(t), [key("signer"), key("curve"), key("w1"), PUMP])
        self.assertEqual(w.decode_tx(t, MINT)["trades"][0]["path"], "event_cpi")

    def test_a_bundle_of_two_trades_and_another_coin_in_the_same_transaction(self):
        c = Curve()
        s1, t1 = c.buy(10 ** 9)
        e1 = event(MINT, key("b1"), True, s1, t1, c)
        s2, t2 = c.buy(3 * 10 ** 9)
        e2 = event(MINT, key("b2"), True, s2, t2, c)
        other = Curve()
        so, to = other.buy(10 ** 9)
        e3 = event(key("other-mint"), key("b3"), True, so, to, other)
        d = w.decode_tx(tx([e1, e3, e2], mode="cpi"), MINT)
        self.assertEqual([x["wallet"] for x in d["trades"]], [key("b1"), key("b2")])       # in the program's order
        self.assertEqual(d["other_mint"], 1)
        self.assertAlmostEqual(d["trades"][1]["rsol"], d["trades"][0]["rsol"] + d["trades"][1]["sol"])

    def test_a_failed_transaction_has_no_trade(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        d = w.decode_tx(tx([event(MINT, key("x"), True, sol, tok, c)], mode="both",
                           err={"InstructionError": [0, {"Custom": 6002}]}), MINT)
        self.assertEqual((d["kind"], d["trades"]), ("failed", []))

    def test_a_foreign_programs_fake_event_is_never_believed(self):
        c = Curve()
        sol, tok = c.buy(5 * 10 ** 10)                   # a 50 SOL "whale buy" to bait copy-traders
        ev = event(MINT, key("whale"), True, sol, tok, c)
        fake = "So1anaFakeProgram1111111111111111111111111"
        t = tx([], mode="log")
        t["meta"]["logMessages"] = ["Program %s invoke [1]" % fake, "Program data: " + base64.b64encode(ev).decode(),
                                    "Program %s success" % fake]
        t["meta"]["innerInstructions"] = [{"index": 0, "instructions": [
            {"programIdIndex": 3, "accounts": [], "data": w.b58encode(w.EVENT_CPI_TAG_LE + ev)}]}]
        t["transaction"]["message"]["accountKeys"].append(fake)
        d = w.decode_tx(t, MINT)
        self.assertEqual((d["kind"], d["trades"], d["foreign"]), ("no_trade", [], 2))
        # the program's own data line after the foreign one returned is believed again
        t["meta"]["logMessages"] += ["Program %s invoke [1]" % PUMP, "Program data: " + base64.b64encode(ev).decode(),
                                     "Program %s success" % PUMP]
        self.assertEqual([x["path"] for x in w.decode_tx(t, MINT)["trades"]], ["event_log"])

    def test_pump_fun_called_by_a_router_is_still_pump_fun(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        d = w.decode_tx(tx([event(MINT, key("r"), True, sol, tok, c)], mode="log",
                           router="JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"), MINT)
        self.assertEqual([x["path"] for x in d["trades"]], ["event_log"])

    def test_the_same_event_both_ways_is_one_trade(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        ev = event(MINT, key("d"), True, sol, tok, c)
        d = w.decode_tx(tx([ev], mode="both"), MINT)
        self.assertEqual([x["path"] for x in d["trades"]], ["event_cpi"])
        self.assertEqual(d["dupes"], 1)

    def test_a_longer_newer_event_decodes_the_same(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        newer = b"\x07" * 32 + (95).to_bytes(8, "little") + (12345).to_bytes(8, "little") + b"\x09" * 32 + \
            (5).to_bytes(8, "little") + (99).to_bytes(8, "little") + b"\x01" + b"\x00" * 32 + b"\x04\x00\x00\x00sell"
        a = w.decode_tx(tx([event(MINT, key("n"), True, sol, tok, c)], mode="cpi"), MINT)["trades"]
        b = w.decode_tx(tx([event(MINT, key("n"), True, sol, tok, c, extra=newer)], mode="cpi"), MINT)["trades"]
        self.assertEqual(a, b)

    def test_a_sell(self):
        c = Curve()
        c.buy(4 * 10 ** 9)
        sol, tok = c.sell(50 * 10 ** 12)
        (t,) = w.decode_tx(tx([event(MINT, key("s"), False, sol, tok, c)], mode="cpi"), MINT)["trades"]
        self.assertFalse(t["buy"])
        self.assertAlmostEqual(t["tokens"], 50e6)
        self.assertAlmostEqual(t["rsol"], 4.0 - t["sol"], places=9)

    def test_a_short_or_odd_event_of_the_mint_is_undecodable(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        ev = event(MINT, key("s"), True, sol, tok, c)
        bad_side = ev[:56] + b"\x07" + ev[57:]
        for raw in (ev[:100], bad_side):
            d = w.decode_tx(tx([raw], mode="cpi"), MINT)
            self.assertEqual(d["kind"], "undecodable", raw[:60])
            self.assertIn("does not parse", d["why"])
        self.assertIsNone(w.parse_trade_event(ev[:128]))
        self.assertIsNotNone(w.parse_trade_event(ev[:129]))

    def test_garbage_never_raises(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        ev = event(MINT, key("g"), True, sol, tok, c)
        good = tx([ev], mode="both")
        cases = [None, "x", 5, [], {}, {"meta": None}, {"meta": "x"}, {"meta": {"err": None}},
                 {"meta": {"err": None, "logMessages": [None, 5, {"a": 1}, "Program data: %%%", "Program data: "]}},
                 {"meta": {"err": None, "innerInstructions": "x"}},
                 {"meta": {"err": None, "innerInstructions": [None, {"instructions": [None, {"data": 5},
                                                                                      {"data": "0OIl"},
                                                                                      {"data": "1" * 9000}]}]}},
                 {"meta": {"err": None, "preTokenBalances": [None, {"mint": MINT, "owner": 5}],
                           "postTokenBalances": "x"}, "transaction": {"message": {"accountKeys": [None, 3]}}},
                 {"slot": "x", "blockTime": "y", "meta": {"err": None}, "transaction": "z"}]
        for case in cases:
            d = w.decode_tx(case, MINT)
            self.assertIn(d["kind"], w.TX_KINDS, case)
            self.assertEqual(d["trades"], [])
        broken = json.loads(json.dumps(good))
        broken["meta"]["innerInstructions"][0]["instructions"][0]["programIdIndex"] = 99
        self.assertEqual(w.decode_tx(broken, MINT)["trades"][0]["path"], "event_log")     # the log still has it
        for s in ("", "0", "I", "l", "O", "abc!", None, 5):
            w.b58decode(s)
        self.assertEqual(w.b58decode("1"), b"\x00")
        for b in (b"", b"\x00", b"\x00\x00\xff", os.urandom(64)):
            self.assertEqual(w.b58decode(w.b58encode(b)), b)

    def test_the_fallback_from_the_balances(self):
        """No event decodes (a truncated log, an older program): the signer's own change in the mint's balances is
        the trade, the curve account's lamports its SOL, the curve's token balance after it the reserves. That
        balance is the real tokens AND the 206.9 M kept for the migration (the whole 1 B supply at the launch), as on
        the chain: the review's p1 (the reserve left in made the price 31 % low and never completed)."""
        c = Curve()
        sol, tok = c.buy(15 * 10 ** 8)
        signer = key("fb")
        keep = 2069 * 10 ** 11                                       # 206.9 M tokens in base units
        t = tx([], mode="log", signer=signer, logs_extra=["Log truncated"])
        t["meta"]["preBalances"][1] = 2 * 10 ** 6                   # the curve account (index 1): rent
        t["meta"]["postBalances"][1] = 2 * 10 ** 6 + sol
        t["meta"]["preTokenBalances"] = [{"accountIndex": 4, "mint": MINT, "owner": key("curve"),
                                          "uiTokenAmount": {"amount": str(10 ** 15), "decimals": 6}}]
        t["meta"]["postTokenBalances"] = [{"accountIndex": 4, "mint": MINT, "owner": key("curve"),
                                           "uiTokenAmount": {"amount": str(c.rtok + keep), "decimals": 6}},
                                          {"accountIndex": 5, "mint": MINT, "owner": signer,
                                           "uiTokenAmount": {"amount": str(tok), "decimals": 6}}]
        d = w.decode_tx(t, MINT, key("curve"))
        self.assertTrue(d["truncated"])
        (f,) = d["trades"]
        self.assertEqual((f["path"], f["wallet"], f["buy"]), ("fallback", signer, True))
        self.assertAlmostEqual(f["sol"], 1.5)
        self.assertAlmostEqual(f["tokens"], tok / 1e6)
        self.assertAlmostEqual(f["vtok"], c.vtok / 1e6, places=3)
        self.assertAlmostEqual(f["vsol"], c.vsol / 1e9, places=6)
        self.assertAlmostEqual(f["rsol"], 1.5, places=6)
        self.assertFalse(f["x"])
        self.assertAlmostEqual(w.RESERVE_TOK, 206.9e6)
        # the completing buy: only the migration's 206.9 M left: complete, about 85 SOL real
        done = copy.deepcopy(t)
        done["meta"]["postTokenBalances"][0]["uiTokenAmount"]["amount"] = str(keep)
        (f,) = w.decode_tx(done, MINT, key("curve"))["trades"]
        self.assertTrue(f["x"])
        self.assertAlmostEqual(f["vtok"], 279.9e6, places=3)
        self.assertAlmostEqual(f["rsol"], 30 * 1.073e9 / 279.9e6 - 30, places=6)
        # a balance no standard curve has (more than the supply): no guessed reserves
        odd = copy.deepcopy(t)
        odd["meta"]["postTokenBalances"][0]["uiTokenAmount"]["amount"] = str(3 * 10 ** 15)
        (f,) = w.decode_tx(odd, MINT, key("curve"))["trades"]
        self.assertEqual((f["path"], f["vsol"], f["vtok"], f["rsol"]), ("fallback", None, None, None))
        # without the curve in the keys: the signer's SOL, less the network fee; no reserves without its balance
        t["transaction"]["message"]["accountKeys"][1] = key("not-the-curve")
        t["meta"]["postTokenBalances"] = t["meta"]["postTokenBalances"][1:]
        t["meta"]["preBalances"][0], t["meta"]["postBalances"][0] = 10 ** 10, 10 ** 10 - sol - 5000 - 18750000
        (f,) = w.decode_tx(t, MINT, key("curve"))["trades"]
        self.assertAlmostEqual(f["sol"], (sol + 18750000) / 1e9)    # pump.fun's fee and rent are in it: less sure
        self.assertIsNone(f["vsol"])
        # a sell by the balances
        t["meta"]["preTokenBalances"] = [{"accountIndex": 5, "mint": MINT, "owner": signer,
                                          "uiTokenAmount": {"amount": str(tok), "decimals": 6}}]
        t["meta"]["postTokenBalances"] = []
        self.assertFalse(w.decode_tx(t, MINT, key("curve"))["trades"][0]["buy"])
        # no token change of the signer: no trade (a migration moves the curve's tokens, a fee claim none)
        t["meta"]["preTokenBalances"] = [{"accountIndex": 4, "mint": MINT, "owner": key("curve"),
                                          "uiTokenAmount": {"amount": "100", "decimals": 6}}]
        d = w.decode_tx(t, MINT, key("curve"))
        self.assertEqual((d["kind"], d["trades"]), ("no_trade", []))


class Clock(object):
    def __init__(self, t=1000.0):
        self.t = t
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def answer(result, id_=1):
    return 200, {}, json.dumps({"jsonrpc": "2.0", "id": id_, "result": result}).encode()


class Scripted(object):
    """A transport that plays a script of answers (status, headers, body) or exceptions, then a default."""

    def __init__(self, script, default=None):
        self.script = list(script)
        self.default = default or answer("ok")
        self.bodies = []

    def __call__(self, body):
        self.bodies.append(json.loads(body))
        x = self.script.pop(0) if self.script else self.default
        if isinstance(x, Exception):
            raise x
        return x


def rpc_with(transport, clock, **kw):
    lim = w.RateLimiter(kw.pop("per_ip", 60), kw.pop("per_method", 30), clock=clock, sleep=clock.sleep,
                        min_gap=kw.pop("min_gap", 0.1))
    return w.Rpc("https://rpc.example", transport=transport, limiter=lim, clock=clock, sleep=clock.sleep, **kw)


class Limits(unittest.TestCase):
    def test_never_more_than_the_limits_in_any_window(self):
        clk = Clock()
        lim = w.RateLimiter(per_ip=20, per_method=8, window=10.0, min_gap=0.05, clock=clk, sleep=clk.sleep)
        times = []
        for i in range(60):
            m = "getTransaction" if i % 3 else "getSignaturesForAddress"
            lim.wait(m)
            times.append((clk.t, m))
        for t, _ in times:
            inside = [x for x in times if t - 10.0 < x[0] <= t]
            self.assertLessEqual(len(inside), 20)
            self.assertLessEqual(sum(1 for x in inside if x[1] == "getTransaction"), 8)
            self.assertLessEqual(sum(1 for x in inside if x[1] == "getSignaturesForAddress"), 8)
        gaps = [b[0] - a[0] for a, b in zip(times, times[1:])]
        self.assertGreaterEqual(min(gaps), 0.05 - 1e-9)
        self.assertGreater(lim.waited, 40.0)            # 40 getTransaction at 8 / 10 s: at least 4 full windows

    def test_slow_cuts_the_limits_with_a_floor(self):
        clk = Clock()
        lim = w.RateLimiter(per_ip=60, per_method=30, clock=clk, sleep=lambda s: None)
        lim.slow()
        self.assertEqual((lim.per_ip, lim.per_method), (42, 21))
        for _ in range(20):
            clk.sleep(10.0)                                     # one cut a window at most
            lim.slow()
        self.assertEqual((lim.per_ip, lim.per_method), (2, 2))

    def test_the_public_defaults_are_under_the_published_limits(self):
        self.assertLess(w.DEFAULTS["per_ip"], 100)
        self.assertLessEqual(w.DEFAULTS["per_method"], 0.9 * 40)       # 10 % under the public 40
        lim = w.RateLimiter()
        self.assertEqual((lim.per_ip, lim.per_method, lim.window), (60, 36, 10.0))

    def test_a_burst_of_429_is_one_cut_and_the_limits_come_back(self):
        """The review's p3: nine 429 answers in a row (one overload) used to cut the limits nine times, for the rest
        of the run (2 calls in 10 s after six: a fifteenth of the speed). Now a burst is one cut (one a window), and
        100 successes in a row raise them a step, back to the configured limits, never past them."""
        clk = Clock()
        lim = w.RateLimiter(per_ip=60, per_method=36, clock=clk, sleep=clk.sleep)
        for _ in range(9):
            lim.slow()
            clk.sleep(1.0)
        self.assertEqual((lim.per_ip, lim.per_method, lim.slowed), (42, 25, 1))
        clk.sleep(10.0)
        lim.slow()                                                  # a new window: a second cut
        self.assertEqual((lim.per_ip, lim.per_method, lim.slowed), (29, 17, 2))
        for _ in range(3000):
            lim.ok()
        self.assertEqual((lim.per_ip, lim.per_method), (60, 36))
        self.assertEqual((lim.low_ip, lim.low_method), (29, 17))
        for _ in range(500):
            lim.ok()
        self.assertEqual((lim.per_ip, lim.per_method), (60, 36))   # never past the configured ones
        # through the client: 9 x 429 then OK answers: one cut, the limits back after a few hundred calls
        script = [(429, {"retry-after": "1"}, b"")] * 9 + [answer(1)] * 2000
        rpc = rpc_with(Scripted(script), clk, per_ip=60, per_method=36, tries=12)
        for _ in range(400):
            rpc.call("getTransaction", ["x"])
        st = rpc.stats()
        self.assertEqual((st["slowed"], st["lowest_per_method"]), (1, 25))
        self.assertGreater(st["per_method"], 25)
        for _ in range(1100):
            rpc.call("getTransaction", ["x"])
        self.assertEqual((rpc.stats()["per_ip"], rpc.stats()["per_method"]), (60, 36))


class Client(unittest.TestCase):
    def test_429_waits_its_retry_after_and_slows_the_limiter(self):
        clk = Clock()
        tr = Scripted([(429, {"retry-after": "7"}, b"Too many requests"), answer([1, 2])])
        rpc = rpc_with(tr, clk)
        self.assertEqual(rpc.call("getSignaturesForAddress", ["c", {"limit": 1000}]), [1, 2])
        self.assertIn(7.0, clk.slept)
        self.assertEqual(rpc.limiter.slowed, 1)
        self.assertEqual((rpc.calls, rpc.ok, rpc.http[429]), (2, 1, 1))
        self.assertEqual(tr.bodies[0]["method"], "getSignaturesForAddress")

    def test_429_without_retry_after_backs_off_exponentially(self):
        clk = Clock()
        tr = Scripted([(429, {}, b""), (429, {}, b""), (429, {"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, b""),
                       answer(5)])
        rpc = rpc_with(tr, clk, backoff_s=1.0)
        self.assertEqual(rpc.call("getTransaction", ["s"]), 5)
        backs = [s for s in clk.slept if s >= 0.5 - 1e-9 and s not in (0.1,)]
        self.assertEqual(len(backs), 3)
        for k, s in enumerate(backs):
            self.assertTrue(0.5 * 2 ** k - 1e-9 <= s <= 2 ** k + 1e-9, (k, s))

    def test_a_json_rpc_429_in_the_body_is_a_429(self):
        clk = Clock()
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": 429, "message": "Too many requests"}}).encode()
        rpc = rpc_with(Scripted([(200, {}, body), answer(1)]), clk)
        self.assertEqual(rpc.call("getTransaction", ["s"]), 1)
        self.assertEqual(rpc.limiter.slowed, 1)

    def test_429_after_429_stops_the_run(self):
        clk = Clock()
        rpc = rpc_with(Scripted([], default=(429, {"retry-after": "1"}, b"")), clk, max_429=4, tries=10)
        with self.assertRaises(w.Blocked):
            rpc.call("getTransaction", ["s"])
        self.assertEqual(rpc.calls, 4)

    def test_403_stops_at_once(self):
        clk = Clock()
        rpc = rpc_with(Scripted([(403, {}, b"Your IP is blocked")]), clk)
        with self.assertRaises(w.Blocked) as cm:
            rpc.call("getTransaction", ["s"])
        self.assertIn("403", str(cm.exception))
        self.assertEqual(rpc.calls, 1)

    def test_network_errors_5xx_and_transient_errors_are_tried_again(self):
        clk = Clock()
        behind = json.dumps({"jsonrpc": "2.0", "id": 1,
                             "error": {"code": -32005, "message": "Node is behind"}}).encode()
        rpc = rpc_with(Scripted([OSError("reset"), (502, {}, b"bad gateway"), (200, {}, b"not json"),
                                 (200, {}, behind), answer({"slot": 9})]), clk)
        self.assertEqual(rpc.call("getTransaction", ["s"]), {"slot": 9})
        self.assertEqual(rpc.retries, 4)

    def test_a_permanent_error_and_out_of_tries_raise(self):
        clk = Clock()
        bad = json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid param"}}).encode()
        rpc = rpc_with(Scripted([(200, {}, bad)]), clk)
        with self.assertRaises(w.RpcError):
            rpc.call("getTransaction", ["s"])
        rpc = rpc_with(Scripted([], default=(503, {}, b"")), clk, tries=3)
        with self.assertRaises(w.RpcError) as cm:
            rpc.call("getTransaction", ["s"])
        self.assertIn("3 tries", str(cm.exception))

    def test_the_budgets(self):
        clk = Clock()
        rpc = rpc_with(Scripted([]), clk, max_calls=3)
        for _ in range(3):
            rpc.call("getTransaction", ["s"])
        with self.assertRaises(w.Budget):
            rpc.call("getTransaction", ["s"])
        self.assertEqual(rpc.calls, 3)
        clk = Clock()
        rpc = rpc_with(Scripted([]), clk, max_s=60.0, per_method=2, per_ip=2)
        n = 0
        with self.assertRaises(w.Budget):
            while True:
                rpc.call("getTransaction", ["s"])
                n += 1
        self.assertLessEqual(clk.t, 1000.0 + 60.0 + 1e-9)          # never sleeps past the deadline
        self.assertLessEqual(n, 14)
        self.assertEqual(w.retry_after({"retry-after": "12"}), 12.0)
        self.assertIsNone(w.retry_after({"retry-after": "9999"}))
        self.assertIsNone(w.retry_after({}))


# ---------------------------------------------------------------- a made-up ledger behind a fake RPC

class Ledger(object):
    """A made-up chain answering getSignaturesForAddress (newest first, `before`, `limit`) and getTransaction for the
    coins added: each trade a transaction with its TradeEvent (the CPI path), on an integer pump.fun curve. Counts
    the calls; `null` lists signatures answered null (once, or always)."""

    def __init__(self):
        self.sigs = {}                                  # curve -> entries, oldest first
        self.txs = {}
        self.calls = []
        self.null = {}
        self.slot = 300000000

    def coin(self, n, t0, trades, creator=None, after=0, failed=(), before_create=0, dev=True):
        """A coin: its create (a dev buy by the creator) at t0 - 1, `trades` [(age, wallet, buy, lamports or base
        units)], `after` more trades past any window (an hour later), failed: indexes of trades whose transaction
        failed. -> (mint, curve)."""
        mint, curve = key("mint%d" % n), key("curve%d" % n)
        c = Curve()
        entries = []
        creator = creator or key("dev%d" % n)
        rows = []
        if dev:
            rows.append((-1.0, creator, True, 10 ** 9))
        rows += list(trades)
        rows += [(3600.0 + i, key("late%d" % i), True, 10 ** 6) for i in range(after)]
        for i, (age, who, buy, amt) in enumerate(rows):
            bt = int(t0 + age)
            slot = self.slot + int((age + 1.0) / 0.4)
            ti = i - (1 if dev else 0)
            sig = w.b58encode(hashlib.sha256(("sig:%d:%d" % (n, i)).encode()).digest() * 2)
            err = {"InstructionError": [0, {"Custom": 1}]} if ti in failed else None
            if err is None:
                sol, tok = c.buy(amt) if buy else c.sell(amt)
                evs = [event(mint, who, buy, sol, tok, c, ts=bt)]
            else:
                evs = []
            t = tx(evs, mode="cpi", signer=who, slot=slot, bt=bt, err=err)
            t["transaction"]["message"]["accountKeys"][1] = curve
            self.txs[sig] = t
            entries.append({"signature": sig, "slot": slot, "err": err, "memo": None, "blockTime": bt,
                            "confirmationStatus": "finalized"})
        self.slot += 10000
        self.sigs[curve] = entries
        return mint, curve

    def __call__(self, body):
        req = json.loads(body)
        m, p = req["method"], req["params"]
        self.calls.append((m, p))
        if m == "getSignaturesForAddress":
            entries = list(reversed(self.sigs.get(p[0], [])))
            opts = p[1] if len(p) > 1 else {}
            if opts.get("before"):
                i = next(k for k, e in enumerate(entries) if e["signature"] == opts["before"])
                entries = entries[i + 1:]
            return answer(entries[:opts.get("limit", 1000)], req["id"])
        if m == "getTransaction":
            sig = p[0]
            if self.null.get(sig, 0):
                if self.null[sig] != "always":
                    self.null[sig] -= 1
                return answer(None, req["id"])
            self.assertions(p[1])
            return answer(self.txs.get(sig), req["id"])
        return 200, {}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32601,
                                                                                 "message": "no such method"}}).encode()

    @staticmethod
    def assertions(opts):
        assert opts["maxSupportedTransactionVersion"] == 0 and opts["commitment"] == "confirmed", opts
        assert opts["encoding"] in ("json", "jsonParsed"), opts


def coin_dict(mint, curve, t0, creator=None):
    return {"mint": mint, "curve": curve, "t0": float(t0), "creator": creator, "symbol": "SYM", "sol_usd": 200.0,
            "skip": None}


def write_tapes(folder, coins, ran=()):
    """Tapes (the recorder's format) with the coins' create lines; the coins in `ran` get curve readings that
    rise to 80 SOL (a runner), the others a flat one."""
    os.makedirs(folder, exist_ok=True)
    lines = [{"k": "start", "t": T0 - 100, "v": 2, "cfg": {}}, {"k": "sol", "t": T0 - 99, "usd": 150.0}]
    for i, (mint, curve, t0) in enumerate(coins):
        lines.append({"k": "create", "t": t0, "m": mint, "symbol": "C%d" % i, "name": "Coin %d" % i,
                      "creator": key("dev-of-%s" % mint), "initialBuy": 0, "solAmount": 0,
                      "bondingCurveKey": curve, "vSolInBondingCurve": 30.0, "vTokensInBondingCurve": 1.073e9,
                      "marketCapSol": 27.96, "is_mayhem_mode": False, "pool": "pump", "_rx": t0})
        for k in range(1, 6):
            rs = (16.0 * k) if mint in ran else 0.1
            lines.append({"k": "c", "t": t0 + k, "m": mint, "s": 1000 + k, "vs": int((30 + rs) * 1e9),
                          "vt": int(30 * 1.073e9 / (30 + rs) * 1e6), "rs": int(rs * 1e9)})
    lines.append({"k": "create", "t": T0 + 5, "m": key("mayhem"), "symbol": "MH", "name": "Mayhem",
                  "creator": key("x"), "bondingCurveKey": key("mh-curve"), "is_mayhem_mode": True, "pool": "pump",
                  "_rx": T0 + 5})
    lines.append({"k": "create", "t": T0 + 6, "m": key("full"), "symbol": "FL", "name": "Full",
                  "creator": key("y"), "bondingCurveKey": key("fl-curve"), "is_mayhem_mode": False,
                  "pool": "pump", "_rx": T0 + 6})
    lines.append({"k": "dec", "t": T0 + 6.5, "m": key("full"), "d": "skip", "why": "watch list full"})
    lines.sort(key=lambda x: x["t"])
    with open(os.path.join(folder, "2026-11-26T08.jsonl"), "w") as fh:
        for x in lines:
            fh.write(json.dumps(x) + "\n")


class Fetching(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wallets-test-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def rpc(self, ledger, **kw):
        clk = Clock()
        return rpc_with(ledger, clk, **kw)

    def test_pagination_back_to_the_create(self):
        """2500 transactions after the window (an hour later and on) come first in the newest-first list: the fetch
        pages back through them (1000 a page, `before` the last one), never fetches one of them, then reads the
        window's own, the oldest first, and stops at the account's first signature (the create)."""
        led = Ledger()
        trades = [(2.0 + 3 * i, key("w%d" % (i % 7)), i % 4 != 3, 10 ** 8 if i % 4 != 3 else 10 ** 12)
                  for i in range(40)]
        mint, curve = led.coin(1, T0, trades, after=2500, failed=(5,))
        rpc = self.rpc(led)
        lines, s = w.fetch_coin(rpc, coin_dict(mint, curve, T0, key("dev1")), window_s=600)
        pages = [p for m, p in led.calls if m == "getSignaturesForAddress"]
        self.assertEqual(len(pages), 3)
        self.assertNotIn("before", pages[0][1])
        self.assertEqual(pages[1][1]["limit"], 1000)
        self.assertEqual(pages[1][1]["before"], led.sigs[curve][::-1][999]["signature"])
        fetched = [p[0] for m, p in led.calls if m == "getTransaction"]
        self.assertEqual(len(fetched), 40)                          # the dev's create and 39 trades; the failed one not
        self.assertEqual(fetched[0], led.sigs[curve][0]["signature"])   # the oldest first: the create
        self.assertTrue(s["complete"], s["why"])
        self.assertEqual((s["sigs"], s["txs"], s["failed_tx"], s["trades"]), (41, 40, 1, 40))
        self.assertEqual(s["create_slot"], led.sigs[curve][0]["slot"])
        self.assertEqual(s["covered_to"], T0 + 600)
        self.assertEqual(s["chain"][0], s["chain"][1])               # every trade's reserves chain with the one before
        self.assertEqual(s["paths"]["event_cpi"], 40)
        self.assertEqual([x["wallet"] for x in lines[:2]], [key("dev1"), key("w0")])
        self.assertEqual(lines[0]["pos"], 0)
        for x in lines:
            self.assertLessEqual(x["t"], T0 + 600)
            for f in ("mint", "sig", "slot", "t", "wallet", "buy", "sol", "tokens", "vsol", "vtok", "rsol", "path"):
                self.assertIn(f, x)

    def test_a_history_that_ends_on_a_full_page(self):
        led = Ledger()
        mint, curve = led.coin(5, T0, [(2.0 + 0.1 * i, key("f%d" % (i % 9)), True, 10 ** 6) for i in range(999)])
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual(sum(1 for m, _ in led.calls if m == "getSignaturesForAddress"), 2)   # the second one empty
        self.assertTrue(s["complete"])
        self.assertEqual(s["create_slot"], led.sigs[curve][0]["slot"])
        self.assertEqual(len(lines), 1000)

    def test_it_stops_paging_once_past_the_create_time(self):
        """A curve with older history (a page that reaches blockTimes before the window): no more pages."""
        led = Ledger()
        mint, curve = led.coin(2, T0, [(5.0, key("a"), True, 10 ** 8)])
        older = [{"signature": w.b58encode(hashlib.sha256(b"old%d" % i).digest()), "slot": 1, "err": None,
                  "blockTime": T0 - 5000 - i} for i in range(1500)]
        led.sigs[curve] = list(reversed(older)) + led.sigs[curve]
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual(sum(1 for m, _ in led.calls if m == "getSignaturesForAddress"), 1)
        self.assertTrue(s["complete"])
        self.assertIsNone(s["create_slot"])                          # the history start was not reached
        self.assertEqual(len(lines), 2)

    def test_a_null_answer_is_asked_again_then_missing(self):
        led = Ledger()
        trades = [(5.0 + i, key("m%d" % i), True, 10 ** 8) for i in range(6)]
        mint, curve = led.coin(3, T0, trades)
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.null[sigs[2]] = 1                           # null once: the second ask gets it
        led.null[sigs[4]] = "always"
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
        self.assertFalse(s["complete"])
        self.assertEqual(s["why"], "missing 1")
        self.assertEqual(s["missing"], 1)
        self.assertEqual(s["covered_to"], led.sigs[curve][4]["blockTime"])   # every trade before the hole is there
        self.assertEqual(len(lines), 6)
        self.assertEqual(sum(1 for m, p in led.calls if m == "getTransaction" and p[0] == sigs[2]), 2)

    def test_the_per_coin_cap(self):
        led = Ledger()
        mint, curve = led.coin(4, T0, [(2.0 + i, key("c%d" % i), True, 10 ** 7) for i in range(30)])
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=10)
        self.assertEqual((s["complete"], s["why"], len(lines)), (False, "cap: 10 transactions", 10))
        self.assertEqual(s["covered_to"], led.sigs[curve][10]["blockTime"])
        self.assertTrue(w.is_done(s))                    # a retry would stop at the same cap

    def write_tapes(self, folder, coins, ran=()):
        write_tapes(folder, coins, ran)

    def test_the_tapes_universe_is_the_watched_coins(self):
        tapes = os.path.join(self.dir, "tapes", "123-1")
        coins = [(key("m%d" % i), key("c%d" % i), T0 + 10 * i) for i in range(3)]
        self.write_tapes(tapes, coins)
        got, system, n = w.tape_coins(os.path.join(self.dir, "tapes"))
        watched = sorted(m for m, c in got.items() if c["skip"] is None)
        self.assertEqual(watched, sorted(c[0] for c in coins))
        self.assertEqual(got[key("mayhem")]["skip"], "mayhem mode")
        self.assertEqual(got[key("full")]["skip"], "watch list full")
        self.assertEqual(got[coins[0][0]]["curve"], coins[0][1])
        self.assertEqual(got[coins[0][0]]["sol_usd"], 150.0)
        self.assertEqual(n["watched"], 3)

    def test_resumable_within_and_across_runs(self):
        """A run cut by its call budget mid-coin leaves that coin "budget" (retried next time) and the finished ones
        done (never fetched again); the next run, with the first one's folder unpacked into --out, goes on."""
        led = Ledger()
        coins = []
        for i in range(4):
            mint, curve = led.coin(10 + i, T0 + 1000 * i, [(3.0 + j, key("r%d" % j), True, 10 ** 7) for j in range(8)])
            coins.append((mint, curve, T0 + 1000 * i))
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, coins)
        out = os.path.join(self.dir, "trades")
        said = []
        rep = w.fetch(tapes, out, window_s=600, max_coins=10, seed=3, rpc=self.rpc(led, max_calls=25), tag="run1",
                      now=T0 + 10 ** 5, say=said.append)
        self.assertEqual(rep["stopped_kind"], "Budget")
        done1 = [c["mint"] for c in rep["coins"] if c["complete"]]
        cut = [c for c in rep["coins"] if not c["complete"]]
        self.assertEqual(len(cut), 1)
        self.assertTrue(cut[0]["why"].startswith("budget"))
        self.assertGreaterEqual(len(done1), 1)
        led.calls = []
        rep2 = w.fetch(tapes, out, window_s=600, max_coins=10, seed=3, rpc=self.rpc(led), tag="run2",
                       now=T0 + 10 ** 5, say=said.append)
        again = sorted(c["mint"] for c in rep2["coins"])
        self.assertEqual(sorted(set(again) | set(done1)), sorted(c[0] for c in coins))
        self.assertFalse(set(again) & set(done1))              # a finished coin is never fetched twice
        self.assertIn(cut[0]["mint"], again)                   # the cut one is fetched again from scratch
        self.assertIsNone(rep2["stopped"])
        summaries, trades = w.read_trades(out)
        best = {m: [s for s in ss if s["complete"]] for m, ss in summaries.items()}
        self.assertTrue(all(best[c[0]] for c in coins))
        self.assertEqual(sorted(os.listdir(out)), ["run1", "run2"])
        rep3 = w.fetch(tapes, out, window_s=600, max_coins=10, seed=3, rpc=self.rpc(led), tag="run3",
                       now=T0 + 10 ** 5, say=said.append)
        self.assertEqual((rep3["picked"], rep3["stopped"]), (0, "nothing to fetch"))

    def test_a_coin_whose_window_is_not_over_waits(self):
        led = Ledger()
        mint, curve = led.coin(30, T0, [(3.0, key("q"), True, 10 ** 7)])
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, [(mint, curve, T0)])
        rep = w.fetch(tapes, os.path.join(self.dir, "t"), window_s=600, rpc=self.rpc(led), tag="x", now=T0 + 300,
                      say=lambda s: None)
        self.assertEqual((rep["picked"], rep["too_fresh"]), (0, 1))

    def test_the_probe_shows_every_transaction_and_keeps_raw_ones(self):
        led = Ledger()
        mint, curve = led.coin(40, T0, [(3.0, key("p1"), True, 10 ** 9), (9.0, key("p1"), False, 10 ** 12)],
                               failed=())
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, [(mint, curve, T0)])
        said = []
        out = os.path.join(self.dir, "t")
        rep = w.fetch(tapes, out, window_s=600, probe=1, rpc=self.rpc(led), tag="probe", now=T0 + 10 ** 5,
                      say=said.append)
        text = "\n".join(said)
        self.assertIn("probe · coin 1/1", text)
        self.assertIn("event_cpi BUY", text)
        self.assertIn("event_cpi SELL", text)
        self.assertIn("chains", text)
        self.assertNotIn("DOES NOT CHAIN", text)
        self.assertNotIn("ODD CURVE", text)
        self.assertIn("event_cpi 3 (its tag in little-endian bytes 3", text)
        with open(os.path.join(out, "probe", "probe_raw.jsonl")) as fh:
            raw = [json.loads(x) for x in fh]
        self.assertEqual([r["kind"] for r in raw], ["event_cpi", "event_cpi"])
        self.assertEqual(rep["totals"]["trades"], 3)
        summaries, _ = w.read_trades(out)
        self.assertTrue(summaries[mint][0]["probe"])
        self.assertFalse(w.is_done(summaries[mint][0]))            # a decoder check is never "done" ...
        rep2 = w.fetch(tapes, out, window_s=600, rpc=self.rpc(led), tag="full", now=T0 + 10 ** 5, say=lambda s: None)
        self.assertEqual([c["mint"] for c in rep2["coins"]], [mint])    # ... the full run fetches it again
        summaries, _ = w.read_trades(out)
        self.assertEqual(sorted(bool(x.get("probe")) for x in summaries[mint]), [False, True])


class JumpLedger(Ledger):
    """The Ledger with one coin's slot clock (a slot every 0.4 s from its create at t0 - 1), getBlockTime, getBlock
    (one made-up signature a slot, of no curve) and `before` resolved by that signature's slot, as the node does."""

    def clocked(self, n, t0, trades, after=0):
        self.base = (self.slot, t0 - 1.0)
        self.blocks = {}                                # a block's signature -> its slot
        return self.coin(n, t0, trades, after=after)

    def __call__(self, body):
        req = json.loads(body)
        m, p = req["method"], req["params"]
        if m == "getBlockTime":
            self.calls.append((m, p))
            s0, t0 = self.base
            return answer(int(t0 + (p[0] - s0) * 0.4 + 1.0), req["id"])
        if m == "getBlock":
            self.calls.append((m, p))
            assert p[1]["transactionDetails"] == "signatures" and p[1]["rewards"] is False, p
            sig = w.b58encode(hashlib.sha256(("blk:%d" % p[0]).encode()).digest())
            self.blocks[sig] = p[0]
            return answer({"blockhash": "x", "signatures": [sig]}, req["id"])
        if m == "getSignaturesForAddress" and len(p) > 1 and p[1].get("before") in self.blocks:
            self.calls.append((m, p))
            slot = self.blocks[p[1]["before"]]
            entries = [e for e in reversed(self.sigs.get(p[0], [])) if e["slot"] < slot]
            return answer(entries[:p[1].get("limit", 1000)], req["id"])
        return Ledger.__call__(self, body)


class History(unittest.TestCase):
    """The review of wallets.py's fetch (scratchpad review_wallets/p2, p5, p6, p8): the history's start is the create,
    a coin busy after its window is reached by a jump, a done coin is done for this run's window."""

    def rpc(self, ledger, **kw):
        return rpc_with(ledger, Clock(), **kw)

    def test_no_history_or_a_late_one_is_never_complete(self):
        """p2: a node with no signature for the curve (no long-term storage, or not this coin's curve), or one whose
        ledger starts 5 minutes after the create: an error, not complete, not done (a later run tries again), and the
        study never uses it."""
        led = Ledger()
        mint, curve = led.coin(60, T0, [(5.0, key("e"), True, 10 ** 8)])
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve.replace(curve[:4], "1111"), T0), window_s=600)
        self.assertEqual((s["complete"], lines, s["create_slot"]), (False, [], None))
        self.assertTrue(s["why"].startswith("error: no signature for the curve"), s["why"])
        self.assertFalse(w.is_done(s))
        rows = [(3.0 + 3 * i, key("x%d" % i), True, 10 ** 7) for i in range(100)]
        mint, curve = led.coin(61, T0, rows)
        led.sigs[curve] = [e for e in led.sigs[curve] if e["blockTime"] >= T0 + 300]    # the node's ledger: 5 min in
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual((s["complete"], lines), (False, []))
        self.assertEqual(s["why"], "error: the history starts +300 s after the create (the node lacks its start)")
        self.assertFalse(w.is_done(s))
        self.assertEqual(sum(1 for m, _ in led.calls if m == "getTransaction"), 0)      # nothing read for nothing

    def test_the_create_slot_is_the_first_that_did_not_fail(self):
        """p8: a failed sniper's transaction one slot before the create is the account's oldest entry: the create's
        slot and time are the create's, not the sniper's."""
        led = Ledger()
        mint, curve = led.coin(62, T0, [(2.0, key("b"), True, 10 ** 8)])
        create = led.sigs[curve][0]
        led.sigs[curve].insert(0, {"signature": w.b58encode(hashlib.sha256(b"snipe").digest()), "slot": create["slot"] - 1,
                                   "err": {"InstructionError": [0, {"Custom": 6000}]}, "blockTime": create["blockTime"],
                                   "memo": None})
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
        self.assertTrue(s["complete"], s["why"])
        self.assertEqual((s["create_slot"], s["create_t"], s["failed_tx"]), (create["slot"], create["blockTime"], 1))

    def test_a_coin_busy_after_its_window_is_reached_by_a_jump(self):
        """p5: 3500 transactions an hour after the window come first in the newest-first list; with 3 pages at most it
        was "pages" (final: 0 trades kept, dropped by what the coin did later). Now the first page's oldest signature
        is past the window by more than an hour: getBlockTime finds a slot just after the window, getBlock one of its
        signatures, and the paging goes on from there: complete, every window trade, a few calls."""
        led = JumpLedger()
        rows = [(3.0 + 7 * i, key("j%d" % (i % 9)), True, 10 ** 7) for i in range(41)]
        mint, curve = led.clocked(63, T0, rows, after=3500)
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_pages=3)
        self.assertTrue(s["complete"], s["why"])
        self.assertEqual((len(lines), s["jumps"]), (42, 1))
        self.assertLessEqual(s["pages"], 3)
        kinds = collections.Counter(m for m, _ in led.calls)
        self.assertEqual(kinds["getBlock"], 1)
        self.assertLessEqual(kinds["getBlockTime"], 4)
        self.assertEqual(kinds["getTransaction"], 42)
        # a node that keeps no such block: the paging goes on as before, and "pages" is no longer final
        led2 = Ledger()
        mint2, curve2 = led2.coin(64, T0, rows, after=3500)
        lines, s = w.fetch_coin(self.rpc(led2), coin_dict(mint2, curve2, T0), window_s=600, max_pages=3)
        self.assertEqual((s["complete"], lines), (False, []))
        self.assertTrue(s["why"].startswith("pages: over 3 signature pages"), s["why"])
        self.assertFalse(w.is_done(s))                              # a later run tries again

    def test_done_is_done_for_this_runs_window(self):
        """p6: a coin fetched with a 600 s window is not done for a run asking 900 s (nor one with less slack before
        the create): fetched again, never mixed in silently."""
        s = {"k": "coin", "complete": True, "why": None, "window_s": 600.0, "t0": T0, "lo": T0 - 120.0}
        self.assertTrue(w.is_done(s) and w.is_done(s, 600.0, 120.0) and w.is_done(s, 300.0, 60.0))
        self.assertFalse(w.is_done(s, 900.0, 120.0))
        self.assertFalse(w.is_done(s, 600.0, 180.0))
        for junk in (None, "x", [], {"complete": True, "window_s": "x", "t0": T0, "lo": T0 - 120}):
            self.assertFalse(w.is_done(junk, 600.0, 120.0) if isinstance(junk, dict) else w.is_done(junk))
        led = Ledger()
        mint, curve = led.coin(65, T0, [(3.0, key("d"), True, 10 ** 7)])
        tmp = tempfile.mkdtemp(prefix="wallets-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        tapes = os.path.join(tmp, "tapes")
        write_tapes(tapes, [(mint, curve, T0)])
        out = os.path.join(tmp, "trades")
        quiet = lambda x: None
        r1 = w.fetch(tapes, out, window_s=600, rpc=self.rpc(led), tag="a", now=T0 + 10 ** 5, say=quiet)
        self.assertEqual(r1["fetched"], 1)
        r2 = w.fetch(tapes, out, window_s=600, rpc=self.rpc(led), tag="b", now=T0 + 10 ** 5, say=quiet)
        self.assertEqual(r2["picked"], 0)
        r3 = w.fetch(tapes, out, window_s=900, rpc=self.rpc(led), tag="c", now=T0 + 10 ** 5, say=quiet)
        self.assertEqual((r3["picked"], r3["fetched"]), (1, 1))     # the longer window: fetched again

    def test_the_pace_says_where_the_run_ends(self):
        """p4: the time budget binds (about 3 transactions a second): every 25 coins, and in the report, how many
        coins an hour, the transactions a coin, the minutes left and the coins expected by the deadline."""
        led = Ledger()
        coins = []
        for i in range(30):
            mint, curve = led.coin(100 + i, T0 + 700 * i, [(3.0 + j, key("p%d" % j), True, 10 ** 7) for j in range(20)])
            coins.append((mint, curve, T0 + 700 * i))
        tmp = tempfile.mkdtemp(prefix="wallets-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        tapes = os.path.join(tmp, "tapes")
        write_tapes(tapes, coins)
        said = []
        clk = Clock()
        rpc = rpc_with(led, clk, max_s=3600.0)
        rep = w.fetch(tapes, os.path.join(tmp, "trades"), window_s=600, rpc=rpc, tag="p", now=T0 + 10 ** 6,
                      say=said.append)
        p = rep["pace"]
        self.assertEqual((p["coins"], p["picked"], p["tx_per_coin"]), (30, 30, 21.0))
        self.assertGreater(p["coins_per_hour"], 0)
        self.assertLess(p["minutes_left"], 60.0)
        self.assertEqual(p["projected"], 30)                        # done: never more than the ones picked
        self.assertTrue(any("pace " in x and "coins/h" in x for x in said[:-1]), said)    # the 25th coin's line
        self.assertIn("about 30 of 30 coins by the deadline", w.summary_text(rep))
        st = rep["rpc"]
        for k in ("lowest_per_ip", "lowest_per_method", "raised"):
            self.assertIn(k, st)


class Sampling(unittest.TestCase):
    def test_uniform_and_never_by_outcome(self):
        """The pick takes mints only. Over many seeds every coin is picked about as often, runners or not, and a
        sample's share of runners is the universe's."""
        rng = random.Random(1)
        mints = [w.b58encode(hashlib.sha256(b"u%d" % i).digest()) for i in range(400)]
        ran = set(rng.sample(mints, 40))                    # 10 % ran; the sampler never sees this set
        hits = dict.fromkeys(mints, 0)
        shares = []
        for seed in range(300):
            pick = w.sample(mints, 100, seed)
            self.assertEqual(len(set(pick)), 100)
            for m in pick:
                hits[m] += 1
            shares.append(sum(1 for m in pick if m in ran) / 100.0)
        mean_share = sum(shares) / len(shares)
        self.assertAlmostEqual(mean_share, 0.10, delta=0.01)
        expect = 300 * 100 / 400.0                          # 75 picks a coin
        chi2 = sum((h - expect) ** 2 / expect for h in hits.values())
        self.assertLess(chi2, 520)                          # 399 degrees of freedom (p ~ 1e-4 at 520)
        self.assertLess(max(hits.values()), 2 * expect)
        self.assertGreater(min(hits.values()), expect / 3)
        self.assertEqual(w.sample(mints, 10, 5), w.sample(list(reversed(mints)), 10, 5))  # the input order is moot
        self.assertEqual(w.sample(mints, 10, 5), w.sample(mints, 10, 5))
        done = w.sample(mints, 10, 5)[:4]
        self.assertEqual(w.sample(mints, 6, 5, done), w.sample(mints, 10, 5)[4:])

    def test_the_fetch_picks_the_same_coins_whatever_they_did_after_the_create(self):
        """Two tape sets with the same create lines, one where some coins ran (their curve readings rise to 80 SOL)
        and one where none did: the same coins are picked."""
        d = tempfile.mkdtemp(prefix="wallets-sample-")
        try:
            coins = [(key("s%d" % i), key("sc%d" % i), T0 + 5 * i) for i in range(30)]
            a, b = os.path.join(d, "a"), os.path.join(d, "b")
            write_tapes(a, coins, ran={c[0] for c in coins[::3]})
            write_tapes(b, coins)
            picks = []
            for tp in (a, b):
                said = []
                rep = w.fetch(tp, os.path.join(d, "out-" + os.path.basename(tp)), window_s=600, max_coins=8, seed=11,
                              rpc=rpc_with(Ledger(), Clock()), tag="x", now=T0 + 10 ** 5, say=said.append)
                picks.append([c["mint"] for c in rep["coins"]])
            self.assertEqual(picks[0], picks[1])
            self.assertEqual(len(picks[0]), 8)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class FakeGitHub(object):
    """GitHub's REST API, made up: the artifact list, the workflow, its runs, each artifact's zip (a redirect)."""

    def __init__(self, artifacts, runs, zips):
        self.artifacts, self.runs, self.zips = artifacts, runs, zips
        self.log = []

    def __call__(self, url, headers):
        self.log.append(url)
        u = urllib.parse.urlsplit(url)
        p = u.path
        if u.netloc == "blob.example.net":
            return 200, {}, self.zips[int(p.rsplit("/", 1)[-1])]
        if p == "/repos/o/r":
            return 200, {}, json.dumps({"default_branch": "main"}).encode()
        if p == "/repos/o/r/actions/workflows/wallets.yml":
            return 200, {}, json.dumps({"id": 77, "path": ".github/workflows/wallets.yml"}).encode()
        if p == "/repos/o/r/actions/artifacts":
            return 200, {}, json.dumps({"total_count": len(self.artifacts), "artifacts": self.artifacts}).encode()
        if p.startswith("/repos/o/r/actions/runs/"):
            rid = int(p.rsplit("/", 1)[-1])
            return (200, {}, json.dumps(self.runs[rid]).encode()) if rid in self.runs else (404, {}, b"{}")
        if p.endswith("/zip"):
            return 302, {"location": "https://blob.example.net/z/%s" % p.split("/")[-2]}, b""
        return 404, {}, b"{}"


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return buf.getvalue()


class Pull(unittest.TestCase):
    def test_the_earlier_runs_trades_accumulate(self):
        d = tempfile.mkdtemp(prefix="wallets-pull-")
        try:
            def art(aid, name, rid):
                return {"id": aid, "name": name, "expired": False, "created_at": "2026-11-26T10:00:00Z",
                        "archive_download_url": "https://api.github.com/repos/o/r/actions/artifacts/%d/zip" % aid,
                        "workflow_run": {"id": rid}}

            def run(rid, wf=77, event="workflow_dispatch", branch="main", repo="o/r",
                    path=".github/workflows/wallets.yml@refs/heads/main"):
                return {"id": rid, "workflow_id": wf, "path": path, "event": event, "head_branch": branch,
                        "head_repository": {"full_name": repo}}
            line = json.dumps({"k": "coin", "mint": "m1", "complete": True}) + "\n"
            gh = FakeGitHub([art(1, "trades-101", 101), art(2, "trades-102", 102), art(3, "tapes-103-1", 103),
                             art(4, "trades-104", 104), art(5, "trades-105", 105)],
                            {101: run(101), 102: run(102), 104: run(104, event="pull_request"),
                             105: run(105, wf=9, path=".github/workflows/other.yml")},
                            {1: _zip({"trades.jsonl": line}), 2: _zip({"trades.jsonl": line}), 4: b"", 5: b""})
            api = w.fetch_tapes.Api("tok", "https://api.github.com", gh, sleep=lambda s: None)
            out = os.path.join(d, "trades")
            os.makedirs(os.path.join(out, "102"))
            with open(os.path.join(out, "102", "trades.jsonl"), "w") as fh:
                fh.write(line)
            said = []
            man = w.pull(api, "o/r", out, say=said.append)
            self.assertEqual([p["name"] for p in man["pulled"]], ["trades-101"])
            self.assertEqual(man["kept"], ["trades-102"])
            self.assertEqual(sorted(man["skipped"]), ["trades-104: a pull_request run", "trades-105: another workflow"])
            self.assertTrue(os.path.exists(os.path.join(out, "101", "trades.jsonl")))
            self.assertFalse(any("/3/zip" in u for u in gh.log))          # a tapes artifact is never touched
            s, _ = w.read_trades(out)
            self.assertEqual(len(s["m1"]), 2)
            # the earlier studies (copystudy-<run id>: the looks copystudy.py --looks counts), never a trades one
            report = json.dumps({"look": {"id": "abc", "combos": 42}})
            gh2 = FakeGitHub([art(6, "copystudy-106", 106), art(7, "trades-107", 107)], {106: run(106), 107: run(107)},
                             {6: _zip({"copystudy.json": report}), 7: _zip({"trades.jsonl": line})})
            api2 = w.fetch_tapes.Api("tok", "https://api.github.com", gh2, sleep=lambda s: None)
            looks = os.path.join(d, "looks")
            man = w.pull(api2, "o/r", looks, say=said.append, prefix="copystudy")
            self.assertEqual([p["name"] for p in man["pulled"]], ["copystudy-106"])
            self.assertEqual(os.listdir(looks), ["106"])
            self.assertFalse(any("/7/zip" in u for u in gh2.log))
            self.assertIn("pull · 1 copystudy artifacts of wallets.yml", said[-1])
        finally:
            shutil.rmtree(d, ignore_errors=True)


class CommandLine(unittest.TestCase):
    def setUp(self):
        env = unittest.mock.patch.dict(os.environ)      # main() turns MEMEBOT_REC / LIVE / FEEDS off for its process:
        env.start()                                     # never for the tests that run after this one
        self.addCleanup(env.stop)

    def test_fetch_end_to_end_and_bad_arguments(self):
        d = tempfile.mkdtemp(prefix="wallets-cli-")
        try:
            led = Ledger()
            mint, curve = led.coin(50, T0, [(4.0, key("z"), True, 10 ** 8)])
            write_tapes(os.path.join(d, "tapes"), [(mint, curve, T0)])
            md = os.path.join(d, "s.md")
            said = []
            code = w.main(["fetch", "--tapes", os.path.join(d, "tapes"), "--out", os.path.join(d, "trades"),
                           "--tag", "77", "--report", os.path.join(d, "r.json"), "--md", md],
                          rpc=rpc_with(led, Clock()), now=T0 + 10 ** 5, say=said.append)
            self.assertEqual(code, 0)
            with open(os.path.join(d, "trades", "77", "trades.jsonl")) as fh:
                kinds = [json.loads(x)["k"] for x in fh]
            self.assertEqual(kinds, ["trade", "trade", "coin"])
            with open(md) as fh:
                self.assertIn("## Wallets", fh.read())
            with open(os.path.join(d, "r.json")) as fh:
                self.assertEqual(json.load(fh)["fetched"], 1)
            for bad in (["fetch", "--tapes", "x", "--out", "y", "--window-s", "abc"],
                        ["fetch", "--tapes", "x", "--out", "y", "--max-calls", "0"],
                        ["fetch", "--out", "y"], ["pull", "--out", "y", "--repo", "not a repo"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                    w.main(bad, say=lambda s: None)
                self.assertEqual(cm.exception.code, 2, bad)
            # a node that refuses everything: exit 1, said
            said = []
            code = w.main(["fetch", "--tapes", os.path.join(d, "tapes"), "--out", os.path.join(d, "t2"), "--tag", "x"],
                          rpc=rpc_with(Scripted([], default=(403, {}, b"blocked")), Clock()), now=T0 + 10 ** 5,
                          say=said.append)
            self.assertEqual(code, 1)
            self.assertTrue(any("stopped the fetch" in s for s in said))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Workflow(unittest.TestCase):
    """.github/workflows/wallets.yml: on demand, read-only, the tapes like study.yml, the earlier trades pulled, the
    fetch, its artifact, the copy study unless it is a probe."""

    def setUp(self):
        with open(os.path.join(ROOT, ".github", "workflows", "wallets.yml"), encoding="utf-8") as fh:
            self.text = fh.read()
        self.body = "\n".join(l for l in self.text.splitlines() if not l.lstrip().startswith("#"))

    def test_the_yaml(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        doc = yaml.safe_load(self.text)
        on = doc.get("on", doc.get(True))
        self.assertEqual(list(on), ["workflow_dispatch"])
        self.assertEqual({k: v["default"] for k, v in on["workflow_dispatch"]["inputs"].items()},
                         {"hours": "96", "max_coins": "1200", "window_s": "600", "seed": "7", "probe": "0",
                          "max_minutes": "300"})
        self.assertEqual(doc["permissions"], {"actions": "read", "contents": "read"})
        self.assertEqual(doc["concurrency"]["group"], "wallets")
        job = doc["jobs"]["wallets"]
        self.assertLessEqual(job["timeout-minutes"], 360)
        self.assertGreaterEqual(job["timeout-minutes"], 300 + 30)
        self.assertEqual(job["env"]["MEMEBOT_LIVE"], "0")
        ups = [s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")]
        names = [u["with"]["name"] for u in ups]
        self.assertIn("trades-${{ github.run_id }}", names)
        tr = ups[names.index("trades-${{ github.run_id }}")]
        self.assertEqual(tr["with"]["retention-days"], 30)
        self.assertIn("always()", str(tr.get("if")))
        py = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/setup-python"))
        self.assertEqual(py["with"]["python-version"], "3.12")

    def test_read_only_and_wired(self):
        for word in ("meme-data", "git push", "git commit", "gh workflow run", "contents: write", "actions: write",
                     "group: memebot", "memebot/bot.py"):
            self.assertNotIn(word, self.body)
        for word in ("workflow_dispatch:", "contents: read", "actions: read", 'MEMEBOT_LIVE: "0"',
                     "memebot/fetch_tapes.py fetch", "--workflow memebot.yml", "memebot/wallets.py pull",
                     "--workflow wallets.yml", "memebot/wallets.py fetch --tapes tapes --out trades",
                     '--tag "$GITHUB_RUN_ID"', "memebot/copystudy.py --trades trades --tapes tapes",
                     '--md "$GITHUB_STEP_SUMMARY"', "name: trades-${{ github.run_id }}",
                     "path: trades/${{ github.run_id }}/", "retention-days: 30",
                     "--prefix copystudy", "--out looks", "--looks looks"):
            self.assertIn(word, self.body)
        reports = self.body[self.body.index("name: copystudy-${{ github.run_id }}"):]
        self.assertIn("overwrite: true", reports)                    # a re-run attempt replaces its own report
        self.assertLess(self.body.index("--prefix copystudy"), self.body.index("memebot/copystudy.py --trades"))
        for line in self.text.splitlines():            # inputs through env, never pasted into a script
            if "${{ inputs." in line and "if:" not in line:
                self.assertRegex(line.strip(), r"^[A-Z_]+: \$\{\{ inputs\.\w+ \}\}$")
        with open(os.path.join(ROOT, ".github", "workflows", "study.yml"), encoding="utf-8") as fh:
            st = fh.read()
        fetch = lambda t: t[t.index("python3 memebot/fetch_tapes.py fetch"):].split("--hours")[0]
        self.assertEqual(fetch(self.text), fetch(st))                # the same tapes download as the study's


if __name__ == "__main__":
    unittest.main()
