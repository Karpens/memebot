"""memebot/wallets.py, the chain's trades for the copy-trading study: the TradeEvent decoder on synthetic transactions
built from the documented layout (the log path, the event-CPI path in both encodings and both tag byte orders, a
bundle of two trades, a failed transaction, a foreign program's fake event, garbage, a longer newer event, the same
event both ways; v1 transactions (SIMD-0385) and shapes the decoder does not know: undecodable, never a guess; the
probe's structure prints), the balances fallback, the RPC client's manners (the rate limiter spread evenly, its cuts
and its recovery timeline, 429 with and without Retry-After and its log line, 403, retries, the budgets, the latency
and the "rpc ·" lines) on a FAKE clock and a FAKE transport, -32015 (a version switch once, the node's full message),
nulls asked again and counted, JSON-RPC errors never taken for nulls, the pagination back to the create on a made-up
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


def v1(t, parsed=False):
    """The same answer as getTransaction gives for a v1 transaction (SIMD-0385; Agave's UiRawMessage from a v1
    message, the research of the first probe): "version": 1, every key inline in accountKeys, a header, top-level
    instructions with stackHeight, a transactionConfig (each field a number or null), no addressTableLookups, and in the
    json encoding empty meta.loadedAddresses (jsonParsed has none)."""
    t = copy.deepcopy(t)
    t["version"] = 1
    m = t["transaction"]["message"]
    m["header"] = {"numRequiredSignatures": 1, "numReadonlySignedAccounts": 0, "numReadonlyUnsignedAccounts": 1}
    m["recentBlockhash"] = key("blockhash")
    m["instructions"] = [{"programId": PUMP, "accounts": [key("signer"), key("curve")], "data": "3Bxs4Bc3VYuGVB19",
                          "stackHeight": 1} if parsed else
                         {"programIdIndex": 2, "accounts": [0, 1], "data": "3Bxs4Bc3VYuGVB19", "stackHeight": 1}]
    m["transactionConfig"] = {"priorityFee": 12345, "computeUnitLimit": 200000, "loadedAccountsDataSizeLimit": None,
                              "heapSize": None}
    m.pop("addressTableLookups", None)
    for g in t["meta"]["innerInstructions"]:
        for ins in g["instructions"]:
            ins["accounts"] = [key("curve")] if parsed else [1]         # an index within the keys (tx()'s 5 is not)
    if not parsed:
        t["meta"]["loadedAddresses"] = {"writable": [], "readonly": []}
    return t


BLOB = __import__("re").compile(r"[1-9A-HJ-NP-Za-km-z]{32,}")     # a base58 key or signature in a log line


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
        # the review's decoder F4: one of the mint's events does not parse beside one that does: undecodable (a hole),
        # never a trade with the other one silently dropped
        s2, t2 = c.buy(10 ** 9)
        bad = bytearray(event(MINT, key("b"), True, s2, t2, c))
        bad[56] = 2
        for mode in ("cpi", "log"):
            d = w.decode_tx(v1(tx([ev, bytes(bad)], mode=mode)), MINT, key("curve"))
            self.assertEqual((d["kind"], d["trades"]), ("undecodable", []), mode)
            self.assertEqual(d["why"], "a TradeEvent of the mint that does not parse (1, besides 1 that do)")
        # ... and with the signer's balances moved, still undecodable: never a guessed fallback
        t = tx([bytes(bad)], signer=key("s"))
        t["meta"]["postTokenBalances"] = [{"accountIndex": 0, "mint": MINT, "owner": key("s"),
                                           "uiTokenAmount": {"amount": "5000000", "decimals": 6}}]
        self.assertEqual(w.decode_tx(t, MINT, key("curve"))["kind"], "undecodable")

    def test_event_cpis_that_cannot_be_read_are_a_hole_when_the_mint_moved(self):
        """The review's decoder F2: pump.fun emits its events as CPIs only now. When the decoder cannot read them (no
        innerInstructions, or the program's inner data not base58: an encoding it does not know) and the mint's token
        balances moved, a trade can hide there: undecodable, never "no_trade" (a trader that is not the fee payer)
        nor a guessed balances fallback (one that is); nothing moved: no_trade as before."""
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        user, curve = key("real-trader"), key("curve")
        base = v1(tx([event(MINT, user, True, sol, tok, c)], mode="cpi"))
        base["meta"]["preTokenBalances"] = [{"accountIndex": 1, "mint": MINT, "owner": curve,
                                             "uiTokenAmount": {"amount": str(10 ** 15), "decimals": 6}}]
        base["meta"]["postTokenBalances"] = [{"accountIndex": 1, "mint": MINT, "owner": curve,
                                              "uiTokenAmount": {"amount": str(c.rtok + 2069 * 10 ** 11),
                                                                "decimals": 6}},
                                             {"accountIndex": 2, "mint": MINT, "owner": user,
                                              "uiTokenAmount": {"amount": str(tok), "decimals": 6}}]
        self.assertEqual(w.decode_tx(base, MINT, curve)["kind"], "trade")
        cases = []
        t = copy.deepcopy(base)
        del t["meta"]["innerInstructions"]
        cases.append((t, "the event CPIs cannot be read: no innerInstructions, and the mint's token balances moved"))
        t = copy.deepcopy(base)
        t["meta"]["innerInstructions"] = None
        t["meta"]["postTokenBalances"][1]["owner"] = key("signer")         # the trader is the fee payer: no fallback
        cases.append((t, "the event CPIs cannot be read: no innerInstructions"))
        t = copy.deepcopy(base)
        ins = t["meta"]["innerInstructions"][0]["instructions"][0]
        ins["data"] = base64.b64encode(w.b58decode(ins["data"])).decode()  # the same bytes as base64 text
        cases.append((t, "the event CPIs cannot be read: 1 pump.fun inner instructions whose data is not base58 (str)"))
        t = copy.deepcopy(base)
        t["meta"]["innerInstructions"][0]["instructions"].append({"programIdIndex": 2, "data": ["x"]})
        cases.append((t, "the event CPIs cannot be read: 1 pump.fun inner instructions whose data is not base58 "
                         "(list)"))                                     # beside a readable event: still a hole
        t = copy.deepcopy(base)
        del t["meta"]["innerInstructions"]
        t["meta"]["postTokenBalances"] = "x"                            # balances not known: they may have moved
        cases.append((t, "the event CPIs cannot be read: no innerInstructions"))
        for t, why in cases:
            d = w.decode_tx(t, MINT, curve)
            self.assertEqual((d["kind"], d["trades"]), ("undecodable", []), why)
            self.assertTrue(d["why"].startswith(why), (why, d["why"]))
        # nothing of the mint moved: no trade can hide there
        t = copy.deepcopy(base)
        del t["meta"]["innerInstructions"]
        t["meta"]["preTokenBalances"] = t["meta"]["postTokenBalances"] = []
        self.assertEqual(w.decode_tx(t, MINT, curve)["kind"], "no_trade")
        # the log still has the event (event_log): read from there, as before
        t = copy.deepcopy(v1(tx([event(MINT, user, True, sol, tok, c)], mode="log")))
        del t["meta"]["innerInstructions"]
        t["meta"]["postTokenBalances"] = base["meta"]["postTokenBalances"]
        self.assertEqual([x["path"] for x in w.decode_tx(t, MINT, curve)["trades"]], ["event_log"])
        # in a fetch: the coin is cut there (never complete with the trade gone)
        led = Ledger()
        mint, cv = led.coin(300, T0, [(3.0 + i, key("bw%d" % i), True, 10 ** 8) for i in range(4)])
        sigs = [e["signature"] for e in led.sigs[cv]]
        led.txs[sigs[2]]["meta"]["innerInstructions"] = None
        led.txs[sigs[2]]["meta"]["postTokenBalances"] = [{"accountIndex": 1, "mint": mint, "owner": cv,
                                                          "uiTokenAmount": {"amount": "1", "decimals": 6}}]
        lines, s = w.fetch_coin(rpc_with(led, Clock()), coin_dict(mint, cv, T0), window_s=600)
        self.assertEqual((s["complete"], s["why"], len(lines)), (False, "undecodable 1", 4))
        self.assertEqual(s["covered_to"], led.sigs[cv][2]["blockTime"])

    def test_the_fallback_reads_the_curve_lamports_only_when_the_balances_match_the_keys(self):
        """The review's integrity F4 (an untested guard): balance lists that do not match the keys say nothing about
        which lamports are the curve's: the fallback's SOL is the signer's then (less the fee), never the lamports
        at the curve's key index of a list that does not line up."""
        c = Curve()
        sol, tok = c.buy(15 * 10 ** 8)
        signer = key("fb2")
        t = tx([], mode="log", signer=signer, logs_extra=["Log truncated"])
        t["meta"]["preBalances"] = [10 ** 10, 2 * 10 ** 6, 10 ** 10]
        t["meta"]["postBalances"] = [10 ** 10 - sol - 5000, 2 * 10 ** 6 + sol, 10 ** 10]
        t["meta"]["postTokenBalances"] = [{"accountIndex": 5, "mint": MINT, "owner": signer,
                                           "uiTokenAmount": {"amount": str(tok), "decimals": 6}}]
        (f,) = w.decode_tx(t, MINT, key("curve"))["trades"]
        self.assertAlmostEqual(f["sol"], sol / 1e9)                       # the curve's lamports (keys and lists match)
        t["meta"]["preBalances"] = [10 ** 10, 7, 2 * 10 ** 6, 10 ** 10]     # one more entry than keys: no curve index
        t["meta"]["postBalances"] = [10 ** 10 - sol - 5000 - 18750000, 7 + 10 ** 9, 2 * 10 ** 6 + sol, 10 ** 10]
        d = w.decode_tx(t, MINT, key("curve"))
        self.assertIn("balances do not match the keys", d["notes"])
        self.assertAlmostEqual(d["trades"][0]["sol"], (sol + 18750000) / 1e9)    # the signer's, never 1.0 SOL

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

    def test_a_v1_transaction_decodes_like_the_others(self):
        """The first probe: 76 % of the pump.fun transactions were v1 (SIMD-0385). Their json / jsonParsed answer has
        the shape the decoder reads (every key inline, the same inner instructions and meta): the same trade as the
        v0 answer, in both encodings, and the version counted."""
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        ev = event(MINT, key("v1"), True, sol, tok, c)
        for parsed in (False, True):
            base = w.decode_tx(tx([ev], mode="cpi", parsed=parsed), MINT, key("curve"))
            d = w.decode_tx(v1(tx([ev], mode="cpi", parsed=parsed), parsed), MINT, key("curve"))
            self.assertEqual((d["kind"], d["version"], d["notes"]), ("trade", "1", []), (parsed, d["why"]))
            self.assertEqual(d["trades"], base["trades"])
            self.assertEqual([t["path"] for t in d["trades"]], ["event_cpi"])
            self.assertEqual(base["version"], "0")
        legacy = tx([ev], mode="cpi")
        legacy["version"] = "legacy"
        self.assertEqual(w.decode_tx(legacy, MINT)["version"], "legacy")
        self.assertEqual(w.decode_tx(legacy, MINT)["kind"], "trade")

    def test_a_shape_the_decoder_does_not_know_is_undecodable_never_a_guess(self):
        """Where the format is not the one documented: undecodable with its why (a hole, never a guessed trade)."""
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        ev = event(MINT, key("u"), True, sol, tok, c)
        cases = []
        t = v1(tx([ev]))
        t["meta"]["loadedAddresses"]["readonly"] = [key("lut")]            # a v1 has no lookup tables
        cases.append((t, "a v1 transaction with address lookups"))
        t = v1(tx([ev]))
        t["transaction"]["message"]["addressTableLookups"] = [{"accountKey": key("t"), "writableIndexes": [0],
                                                               "readonlyIndexes": []}]
        cases.append((t, "a v1 transaction with address lookups"))
        t = tx([ev])
        t["version"] = "legacy"
        t["meta"]["loadedAddresses"] = {"writable": [key("w")], "readonly": []}
        cases.append((t, "a legacy transaction with address lookups"))
        t = v1(tx([ev]))
        t["version"] = 2
        cases.append((t, "transaction version 2 (unknown to the decoder)"))
        t = tx([ev])
        t["version"] = "v1"
        cases.append((t, "transaction version 'v1' (unknown to the decoder)"))
        t = tx([ev])
        t["transaction"]["message"]["accountKeys"] = []
        cases.append((t, "no account keys"))
        t = tx([ev], mode="cpi")                                          # the program's index past the keys, and no
        t["meta"]["innerInstructions"][0]["instructions"][0]["programIdIndex"] = 9     # log line has the event
        cases.append((t, "an event CPI of the mint whose program is not resolved (1, an index past the 3 keys)"))
        for t, why in cases:
            d = w.decode_tx(t, MINT, key("curve"))
            self.assertEqual((d["kind"], d["trades"]), ("undecodable", []), why)
            self.assertTrue(d["why"].startswith(why), (why, d["why"]))
            self.assertIn(d["kind"], w.TX_KINDS)
        # another program's event CPI of the mint with a resolved program is still a fake (never believed, counted)
        t = tx([ev], mode="cpi", extra_keys=["So1anaFakeProgram1111111111111111111111111"])
        t["meta"]["innerInstructions"][0]["instructions"][0]["programIdIndex"] = 3
        d = w.decode_tx(t, MINT, key("curve"))
        self.assertEqual((d["kind"], d["foreign"]), ("no_trade", 1))
        t = v1(tx([ev]))
        t["transaction"]["message"]["addressTableLookups"] = []
        self.assertEqual(w.decode_tx(t, MINT)["notes"], ["v1 with an empty addressTableLookups"])
        # an index past the keys elsewhere (a top-level instruction) is only a note
        t = v1(tx([ev]))
        t["transaction"]["message"]["instructions"][0]["accounts"] = [0, 40]
        d = w.decode_tx(t, MINT, key("curve"))
        self.assertEqual((d["kind"], d["notes"]), ("trade", ["index past the keys"]))

    def test_the_skeleton_shows_the_structure_never_a_blob(self):
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        t = v1(tx([event(MINT, key("sk"), True, sol, tok, c)]))
        d = w.decode_tx(t, MINT)
        sk = w.skeleton(t, d)
        for part in ("skeleton · version 1", "message {accountKeys [3 str], header {numReadonlySignedAccounts:0,",
                     "transactionConfig {computeUnitLimit:200000,heapSize:null,loadedAccountsDataSizeLimit:null,"
                     "priorityFee:12345}", "loadedAddresses writable 0 readonly 0",
                     "innerInstructions 1 groups, 1 instructions", "largest account index 2 of 3 keys",
                     "pump.fun inner heads e445a52e51cb9a1d+bddb7fd34ee661ee x1", "decoded trade, 1 trades"):
            self.assertIn(part, sk)
        self.assertIsNone(BLOB.search(sk), sk)
        self.assertNotIn("addressTableLookups", sk)
        for junk in (None, "x", {}, {"transaction": "x", "meta": 5}):
            self.assertIsNone(BLOB.search(w.skeleton(junk)))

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
            clk.sleep(30.0)                                     # one cut in 30 s at most
            lim.slow()
        self.assertEqual((lim.per_ip, lim.per_method), (8, 8))  # never under 8 calls in 10 s
        lim = w.RateLimiter(per_ip=60, per_method=30, clock=clk, sleep=lambda s: None, floor=2)
        for _ in range(20):
            clk.sleep(30.0)
            lim.slow()
        self.assertEqual((lim.per_ip, lim.per_method), (2, 2))
        lim = w.RateLimiter(per_ip=5, per_method=3, clock=clk, sleep=lambda s: None)
        lim.slow()
        self.assertEqual((lim.per_ip, lim.per_method), (3, 2))  # tiny limits: a floor of half of them

    def test_calls_are_spread_evenly_never_a_burst(self):
        """The first probe's 36 calls went out in 3.6 s (min_gap 0.1 s), then waited: a burst. Now one call of a
        method every 10 s / its limit (0.28 s at 36), one of any every 10 s / per_ip."""
        clk = Clock()
        lim = w.RateLimiter(per_ip=60, per_method=36, clock=clk, sleep=clk.sleep)
        times = []
        for i in range(80):
            m = "getSignaturesForAddress" if i % 10 == 0 else "getTransaction"
            lim.wait(m)
            times.append((clk.t, m))
        tx = [t for t, m in times if m == "getTransaction"]
        self.assertGreaterEqual(min(b - a for a, b in zip(tx, tx[1:])), 10.0 / 36 - 1e-9)
        self.assertGreaterEqual(min(b[0] - a[0] for a, b in zip(times, times[1:])), 10.0 / 60 - 1e-9)
        for t, _ in times:
            inside = [x for x in times if t - 10.0 < x[0] <= t]
            self.assertLessEqual(sum(1 for x in inside if x[1] == "getTransaction"), 36)
        rate = (len(tx) - 1) / (tx[-1] - tx[0])
        self.assertTrue(3.4 < rate <= 3.6 + 1e-9, rate)                                 # 3.6 a second at most

    def test_the_public_defaults_are_under_the_published_limits(self):
        self.assertLess(w.DEFAULTS["per_ip"], 100)
        self.assertLessEqual(w.DEFAULTS["per_method"], 0.9 * 40)       # 10 % under the public 40
        lim = w.RateLimiter()
        self.assertEqual((lim.per_ip, lim.per_method, lim.window), (60, 36, 10.0))

    def test_a_burst_of_429_is_one_cut_and_the_limits_come_back(self):
        """The review's p3: nine 429 answers in a row (one overload) are one cut (one in 30 s at most), and the limits
        come back once the node stops throttling: a step (a sixth of the configured limits) each 10 s without a 429
        up to 85 % of the ceiling (the limits the last cut came from), then +1 a method every 30 s (congestion
        avoidance), and once past the ceiling without a 429 it is forgotten: fast again, never past the configured
        limits. The first probe's limiter raised a step a 100 real results only: five cuts in its first minute left it
        at 4 calls in 10 s for 38 minutes; the next one's fast rise alone climbed straight back over a lower node
        limit every cycle (the review's ratelimit F1)."""
        clk = Clock()
        lim = w.RateLimiter(per_ip=60, per_method=36, clock=clk, sleep=clk.sleep)
        for _ in range(9):
            lim.slow()
            clk.sleep(1.0)
        self.assertEqual((lim.per_ip, lim.per_method, lim.slowed, lim.n429), (42, 25, 1, 9))
        self.assertEqual(lim.limits()["ceiling"], [36, 60])
        clk.sleep(30.0)
        self.assertTrue(lim.slow())                                 # 30 s on: a second cut
        self.assertEqual((lim.per_ip, lim.per_method, lim.slowed), (29, 17, 2))
        self.assertEqual(lim.limits()["ceiling"], [25, 42])        # where the node throttled this time
        t429 = clk.t
        timeline = []
        for _ in range(200):                                        # an answer every second, none a 429
            clk.sleep(1.0)
            if lim.ok():
                timeline.append((round(clk.t - t429), lim.per_method, lim.per_ip, lim.mode))
        self.assertEqual(timeline, [(10, 21, 35, "fast"),                       # to 85 % of the ceiling 25/42
                                    (40, 22, 37, "slow"), (70, 23, 39, "slow"), (100, 24, 41, "slow"),
                                    (130, 25, 43, "slow"), (160, 26, 45, "slow"),   # past the ceiling, no 429:
                                    (170, 32, 55, "fast"), (180, 36, 60, "fast")])  # it was a passing one
        self.assertEqual((lim.per_ip, lim.per_method, lim.raised), (60, 36, 8))     # never past the configured ones
        self.assertEqual((lim.low_ip, lim.low_method, lim.limits()["ceiling"]), (29, 17, None))
        # every 429 restarts the quiet time, cut or not
        lim.slow()
        clk.sleep(9.0)
        lim.slow()                                                  # the same burst: no second cut ...
        clk.sleep(9.0)
        self.assertFalse(lim.ok())                                  # ... but no raise 9 s after it
        clk.sleep(1.0)
        self.assertTrue(lim.ok())
        self.assertEqual(lim.limits()["cuts"], 3)
        clk.sleep(1.0)
        self.assertTrue(lim.slow())                                 # a 429 after a raise is a new signal: cut,
        self.assertEqual(lim.limits()["cuts"], 4)                   # 11 s after the last cut

    def test_a_node_limit_under_ours_is_met_with_few_429_and_never_stops_the_run(self):
        """The review's ratelimit F1: a fake node that allows 20 (or 15, 30) getTransaction in any 10 s, a 429 counted
        in its window too, 0.2 s an answer, for an hour of the CLI's default limiter (60 / 36): never Blocked (the
        "60 x 429 in 300 s" stop), under one 429 a minute (the fast rise alone made 7 to 12 a minute and stopped the
        run in 5 minutes), and nearly the node's own rate. A node over our limits never answers 429; the first
        probe's passing burst (a 429 every 5 s for 31 s) costs a few minutes."""
        def run(limit, minutes=60, burst=False):
            clk = Clock()
            seen = collections.deque()
            sent = []

            def node(body):
                now = clk()
                while seen and seen[0] <= now - 10.0:
                    seen.popleft()
                over = len(seen) >= limit or (burst and now - 1000.0 < 31.0 and int(now - 1000.0) % 5 == 0)
                seen.append(now)
                clk.t += 0.2
                sent.append((now, over))
                return (429, {}, b"") if over else answer({"slot": 1})
            lim = w.RateLimiter(per_ip=60, per_method=36, clock=clk, sleep=clk.sleep)
            rpc = w.Rpc("https://rpc.example", transport=node, limiter=lim, clock=clk, sleep=clk.sleep,
                        max_s=minutes * 60.0)
            back = None
            with self.assertRaises(w.Budget):
                while True:
                    try:
                        rpc.call("getTransaction", ["s"])
                    except w.RpcError:
                        pass
                    if back is None and lim.slowed and lim.per_method == 36:
                        back = clk.t - 1000.0
            t429 = [t for t, over in sent if over]
            worst = max([sum(1 for u in t429 if t - 300.0 < u <= t) for t in t429] or [0])
            return rpc.ok / (minutes * 60.0), 60.0 * len(t429) / (minutes * 60.0), worst, back
        for limit in (15, 20, 30):
            rate, per_min, worst, _ = run(limit)
            self.assertLess(per_min, 1.0, limit)
            self.assertLess(worst, 25, limit)                           # 60 in 300 s would stop the run
            self.assertGreater(rate, 0.85 * limit / 10.0, limit)       # nearly the node's own rate
        rate, per_min, worst, _ = run(40, minutes=10)
        self.assertEqual(per_min, 0.0)
        self.assertAlmostEqual(rate, 3.6, delta=0.05)
        rate, per_min, worst, back = run(40, minutes=20, burst=True)
        self.assertLess(back, 240.0)                                    # back to 36 / 10 s within 4 minutes

    def test_the_client_recovers_counting_every_answer_that_is_not_a_429(self):
        """Through the client: three 429 then answers that are JSON-RPC errors (the probe's -32015s: 80 % of its
        answers): the node did not throttle, the limits are back to 85 % of the ceiling 10 s after the last 429 and
        at the configured ones about three minutes later (+1 every 30 s); the 429 streak is reset by them (429,
        error, 429, error ... never stops the run as "429 after 429")."""
        clk = Clock()
        err = json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid params"}}).encode()
        script = [(429, {"retry-after": "1"}, b"")] * 3 + [(200, {}, err)] * 2000
        rpc = rpc_with(Scripted(script), clk, per_ip=60, per_method=36)
        t0 = clk.t
        with self.assertRaises(w.RpcError):
            rpc.call("getTransaction", ["x"])
        self.assertEqual((rpc.limiter.per_method, rpc.limiter.slowed), (25, 1))
        while rpc.limiter.per_method < 30:
            with self.assertRaises(w.RpcError):
                rpc.call("getTransaction", ["x"])
        self.assertLess(clk.t - t0, 20.0)                           # fast to 85 % of the ceiling 36
        while rpc.limiter.per_method < 36:
            with self.assertRaises(w.RpcError):
                rpc.call("getTransaction", ["x"])
        self.assertTrue(150.0 < clk.t - t0 < 200.0, clk.t - t0)     # then +1 every 30 s
        self.assertEqual((rpc.limiter.per_ip, rpc.ok, rpc.errors[-32602]), (60, 0, rpc.calls - 3))
        clk = Clock()
        rpc = rpc_with(Scripted([(429, {"retry-after": "1"}, b""), (200, {}, err)] * 20), clk, max_429=4)
        for _ in range(20):
            with self.assertRaises(w.RpcError):                     # never Blocked: each 429 is followed by an answer
                rpc.call("getTransaction", ["x"])
        self.assertEqual(rpc.streak_429, 0)

    def test_many_429_in_five_minutes_stop_the_run_too(self):
        clk = Clock()
        rpc = rpc_with(Scripted([(429, {"retry-after": "1"}, b""), answer(1)] * 100), clk)
        with self.assertRaises(w.Blocked) as cm:
            for _ in range(100):
                rpc.call("getTransaction", ["x"])
        self.assertIn("60 answers were 429", str(cm.exception))
        self.assertEqual(rpc.limiter.n429, 60)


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

    def test_a_refusal_in_the_body_stops_at_once_too(self):
        """The review's ratelimit F3: a front end that answers HTTP 200 with a JSON-RPC error 403 / 401 ("Your IP or
        provider is blocked") refuses this client as the HTTP status does: Blocked at the first, never a
        per-signature "missing" at full speed, and never an answer that raises the limits or resets the 429 streak."""
        for code in (403, 401):
            clk = Clock()
            rpc = rpc_with(Scripted([(429, {"retry-after": "1"}, b""),
                                     rpc_error(code, "Your IP or provider is blocked from this endpoint")] * 5), clk)
            with self.assertRaises(w.Blocked) as cm:
                rpc.call("getTransaction", ["s"])
            self.assertIn("JSON-RPC %d" % code, str(cm.exception))
            self.assertIn("blocked from this endpoint", str(cm.exception))
            self.assertEqual((rpc.calls, rpc.streak_429, rpc.limiter.raised, rpc.limiter.oks), (2, 1, 0, 0))

    def test_a_transient_error_out_of_tries_keeps_its_code(self):
        """The review's decoder F3: a signature the node answers -32603 every time is tried 6 times, then raised WITH
        its code (the node's answer for it, not a lost call): in a fetch it is "missing", counted under its code,
        never asked again as a null (18 calls and three backoff ladders before). Out of tries on 5xx / network errors
        / 429 there was no JSON-RPC answer: no code (asked again like a null)."""
        clk = Clock()
        rpc = rpc_with(Scripted([rpc_error(-32603, "Internal error")] * 6), clk)
        with self.assertRaises(w.RpcError) as cm:
            rpc.call("getTransaction", ["s"])
        self.assertEqual((cm.exception.code, cm.exception.message, rpc.calls), (-32603, "Internal error", 6))
        self.assertIn("gave up after 6 tries", str(cm.exception))
        rpc = rpc_with(Scripted([rpc_error(-32603, "Internal error")] * 5 + [(503, {}, b"")]), clk)
        with self.assertRaises(w.RpcError) as cm:
            rpc.call("getTransaction", ["s"])
        self.assertIsNone(cm.exception.code)                    # the last try had no JSON-RPC answer
        led = ScriptedLedger()
        mint, curve = led.coin(400, T0, [(3.0 + i, key("tw%d" % i), True, 10 ** 8) for i in range(3)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.script[sigs[2]] = [rpc_error(-32603, "Internal error")] * 100
        rpc = rpc_with(led, Clock())
        lines, s = w.fetch_coin(rpc, coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual(sum(1 for m, p in led.calls if m == "getTransaction" and p[0] == sigs[2]), 6)
        self.assertEqual((s["complete"], s["why"], s["errors"]), (False, "missing 1", {"-32603": 1}))
        self.assertEqual(s["nulls"], {"asked_again": 0, "recovered": 0, "still_missing": 0, "not_asked": 0})
        self.assertEqual((s["covered_to"], s["hole"]["sig"], s["hole"]["kind"]),
                         (led.sigs[curve][2]["blockTime"], sigs[2], "missing"))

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

    def test_each_429_is_in_the_log_with_what_we_did_before_it(self):
        """The first probe's six 429 said nothing (no Retry-After, no body, not our own pace): each one is a line."""
        clk = Clock()
        said = []
        hd = {"retry-after": "2", "x-ratelimit-method-remaining": "0", "content-type": "application/json"}
        body = b'{"jsonrpc":"2.0","error":{"code":429,"message":"Too many requests for a specific RPC call"}}'
        rpc = rpc_with(Scripted([answer(1)] * 5 + [(429, hd, body), answer(2)]), clk, per_ip=60, per_method=36,
                       say=said.append)
        for _ in range(6):
            rpc.call("getTransaction", ["x"])
        (line,) = [x for x in said if "429 #" in x]
        for part in ("rpc · 429 #1 at +", "getTransaction 429",
                     "our calls in the 10 s before: 6 of this method, 6 in all",
                     "limits 36/60 -> 25/42 per 10 s (cut)", "Retry-After 2 s", "x-ratelimit-method-remaining: 0",
                     "Too many requests for a specific RPC call", "streak 1"):
            self.assertIn(part, line)
        self.assertEqual(rpc.stats()["first_429"][0]["retry_after"], 2.0)
        self.assertEqual(rpc.stats()["n429"], 1)

    def test_the_first_errors_of_a_code_are_said_in_full(self):
        clk = Clock()
        said = []
        long_msg = "x" * 400 + ' "maxSupportedTransactionVersion": 1'
        rpc = rpc_with(Scripted([rpc_error(-32602, long_msg)] * 5), clk, say=said.append)
        for _ in range(5):
            with self.assertRaises(w.RpcError) as cm:
                rpc.call("getTransaction", ["x"])
        self.assertEqual((cm.exception.code, cm.exception.message), (-32602, long_msg))
        lines = [x for x in said if "JSON-RPC error -32602" in x]
        self.assertEqual(len(lines), 3)                                 # the first three of a code, never more
        self.assertTrue(lines[0].endswith(long_msg))                    # never cut at 160 characters
        self.assertEqual(rpc.stats()["errors"], {"-32602": 5})

    def test_the_latency_and_a_pace_line_every_minute(self):
        """Every call's time on the wire (the transport's, never the limiter's wait), p50 / p90 / max, the limits now
        and lowest, and whether one connection's latency or the limiter binds: an "rpc ·" line a minute."""
        clk = Clock()
        said = []

        def slow(body, n=[0]):
            n[0] += 1
            clk.t += 0.6 if n[0] % 5 == 0 else 0.2                     # a fifth of the answers take 0.6 s
            return answer({"slot": n[0]})
        rpc = rpc_with(slow, clk, per_ip=60, per_method=36, say=said.append)
        for _ in range(300):
            rpc.call("getTransaction", ["x"])
        la = rpc.latency("getTransaction")
        self.assertEqual((la["n"], la["mean"], la["p50"], la["p90"], la["max"]), (300, 0.28, 0.2, 0.6, 0.6))
        ticks = [x for x in said if x.startswith("rpc · +")]
        self.assertGreaterEqual(len(ticks), 1)
        # a fifth of the answers over the limiter's 0.28 s spacing: one connection does 2.9/s of the 3.6/s allowed,
        # LATENCY-BOUND although the p50 (0.2 s) is under the spacing: the mean decides (the review's ratelimit F2)
        for part in ("calls (", "/s lately", "/s overall", "limits 36/60 per 10 s of 36/60 (lowest 36/60",
                     "getTransaction mean 0.28 s p50 0.20 s p90 0.60 s", "MB in",
                     "time on the wire 8", "waiting for the limiter 1",
                     "getTransaction on one connection does 2.9/s at its latencies, the limiter allows 3.6/s now "
                     "(3.6/s configured): LATENCY-BOUND (a second connection would gain up to 23 %)"):
            self.assertIn(part, ticks[-1])
        self.assertAlmostEqual(300 / (clk.t - 1000.0), 2.9, delta=0.1)     # what it did indeed

        def pace(lat, script429=0, n=30):
            c = Clock()
            k = [0]

            def tr(body):
                k[0] += 1
                if k[0] <= script429:
                    return 429, {"retry-after": "1"}, b""               # fast: never a latency sample
                c.t += lat(k[0])
                return answer(1)
            r = rpc_with(tr, c, per_ip=60, per_method=36)
            for _ in range(n):
                r.call("getTransaction", ["x"])
            return r
        # one connection at 0.5 s an answer does 2 a second: the limiter's 3.6 is not what binds
        rpc2 = pace(lambda i: 0.5)
        self.assertIn("getTransaction on one connection does 2.0/s at its latencies, the limiter allows 3.6/s now "
                      "(3.6/s configured): LATENCY-BOUND", rpc2.pace_line())
        st = rpc2.stats()
        self.assertEqual((st["latency"]["getTransaction"]["p50"], st["tx_version"]), (0.5, 1))
        self.assertEqual((st["bound"]["verdict"], st["bound"]["one"]), ("LATENCY-BOUND", 2.0))
        self.assertAlmostEqual(st["calls_per_s"], 2.0, delta=0.05)
        # a fast node: the limiter binds
        self.assertEqual(pace(lambda i: 0.1).bound()["verdict"], "limiter-bound")
        # the review's case (a): a heavy tail (4 of 5 at 0.15 s, 1 at 1.5 s; p50 0.15 s): LATENCY-BOUND, about 1.9/s
        b = pace(lambda i: 1.5 if i % 5 == 0 else 0.15, n=500).bound()
        self.assertEqual(b["verdict"], "LATENCY-BOUND")
        self.assertAlmostEqual(b["one"], 1.9, delta=0.05)
        # (b): after one 429 cut (25/42: 2.5/s now), 0.33 s an answer: the limiter's CURRENT 2.5/s binds, never the
        # configured 3.6/s; the 429 (0 s) is no latency sample
        r = pace(lambda i: 0.33, script429=1, n=21)
        b = r.bound()
        self.assertEqual((b["verdict"], b["allowed"], b["configured"], b["one"]), ("limiter-bound", 2.5, 3.6, 2.5))
        self.assertEqual((r.latency("getTransaction")["n"], r.latency("getTransaction")["p50"]), (21, 0.33))
        self.assertIn("the limiter allows 2.5/s now (3.6/s configured): limiter-bound", r.pace_line())
        # a time-out is in the tail; a JSON-RPC 429 in a 200 is not a sample either
        c = Clock()

        def flaky(body, n=[0]):
            n[0] += 1
            c.t += 30.0 if n[0] == 1 else 0.2
            if n[0] == 1:
                raise OSError("timed out")
            if n[0] == 2:
                return 200, {}, json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": 429,
                                                                                 "message": "slow down"}}).encode()
            return answer(1)
        r = rpc_with(flaky, c)
        r.call("getTransaction", ["x"])
        self.assertEqual((r.latency("getTransaction")["n"], r.latency("getTransaction")["max"]), (2, 30.0))
        self.assertAlmostEqual(r.wire_s, 30.4)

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
        assert opts["maxSupportedTransactionVersion"] == 1 and opts["commitment"] in ("confirmed", "finalized"), opts
        assert opts["encoding"] in ("json", "jsonParsed"), opts


def rpc_error(code, message, id_=1):
    return 200, {}, json.dumps({"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}).encode()


AGAVE_32015 = ("Transaction version (%d) is not supported by the requesting client. Please try the request again "
               "with the following configuration parameter: \"maxSupportedTransactionVersion\": %d")


class ScriptedLedger(Ledger):
    """The Ledger with scripted answers for some signatures' first getTransaction calls (script: sig -> answers),
    and an Agave node's manners after txv1: a transaction whose version is above the request's
    maxSupportedTransactionVersion is answered -32015 with the node's own text, never the transaction."""

    def __init__(self):
        Ledger.__init__(self)
        self.script = {}

    def __call__(self, body):
        req = json.loads(body)
        m, p = req["method"], req["params"]
        if m == "getTransaction":
            if self.script.get(p[0]):
                self.calls.append((m, p))
                return self.script[p[0]].pop(0)
            t = self.txs.get(p[0])
            v = t.get("version") if isinstance(t, dict) else None
            mx = p[1].get("maxSupportedTransactionVersion")
            if isinstance(v, int) and (mx is None or v > mx):
                self.calls.append((m, p))
                return rpc_error(-32015, AGAVE_32015 % (v, v), req["id"])
            if not self.null.get(p[0]):
                self.calls.append((m, p))
                return answer(t, req["id"])
        return Ledger.__call__(self, body)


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
        # null twice more at most, after the coin's other transactions, the last one "finalized"; counted
        asks = [p[1]["commitment"] for m, p in led.calls if m == "getTransaction" and p[0] == sigs[4]]
        self.assertEqual(asks, ["confirmed", "confirmed", "finalized"])
        order = [p[0] for m, p in led.calls if m == "getTransaction"]
        self.assertEqual(order[:7], sigs)                               # every first ask before any ask again
        self.assertEqual(s["nulls"], {"asked_again": 2, "recovered": 1, "still_missing": 1, "not_asked": 0})
        self.assertEqual(s["tx_kinds"]["missing"], 1)
        self.assertEqual([x["sig"] for x in lines], [sg for sg in sigs if sg != sigs[4]])   # the recovered one in its
        self.assertEqual(s["chain"], [4, 5])                    # place: it chains; only the real hole (sig 4) breaks
        self.assertEqual(s["hole"], {"sig": sigs[4], "pos": 4, "kind": "missing"})

    def test_a_recovered_null_is_read_never_a_cut(self):
        """The review's integrity F1 and F2: a null that comes back on the ask again is read: covered_to is the first
        transaction NOT read (the hole after it, an undecodable one or a JSON-RPC error), never the recovered one's
        time (the study dropped every trade between them), and the reserves chain counts it in its place (three
        recovered nulls were three breaks: "2 of 5", the first probe's symptom of real holes)."""
        for hole in ("undecodable", "json-rpc"):
            led = ScriptedLedger()
            mint, curve = led.coin(77, T0, [(5.0 + 10 * i, key("q%d" % i), True, 10 ** 8) for i in range(6)])
            sigs = [e["signature"] for e in led.sigs[curve]]
            led.null[sigs[1]] = 1
            if hole == "undecodable":
                led.txs[sigs[5]]["meta"] = None
            else:
                led.script[sigs[5]] = [rpc_error(-32009, "Slot 1 was skipped, or missing in long-term storage")]
            lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
            self.assertEqual(s["nulls"], {"asked_again": 1, "recovered": 1, "still_missing": 0, "not_asked": 0})
            self.assertEqual(s["covered_to"], led.sigs[curve][5]["blockTime"], hole)       # +45 s, never +5 s
            self.assertEqual(sum(1 for x in lines if x["t"] < s["covered_to"]), 5)         # what the study keeps
            self.assertEqual(s["hole"]["sig"], sigs[5])
        led = Ledger()
        mint, curve = led.coin(88, T0, [(5.0 + 10 * i, key("c%d" % i), True, 10 ** 8) for i in range(8)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        for i in (2, 4, 6):
            led.null[sigs[i]] = 1
        said = []
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, show=said.append)
        self.assertEqual((s["complete"], len(lines), s["chain"], s["hole"]), (True, 9, [8, 8], None))
        self.assertEqual(w.chain_count(lines), [8, 8])
        text = "\n".join(said)                          # the probe's live hint never calls a recovered null a break
        self.assertNotIn("DOES NOT CHAIN", text)
        self.assertEqual(text.count("one before it is asked again: the chain is checked at the end"), 3)

    def test_a_null_still_waiting_when_the_budget_ends_cuts_the_coin(self):
        """The review's integrity F4 (the safety half of covered_to had no test): a null queued to be asked again when
        the budget ends was never read: covered_to is its blockTime (+15 s), not the budget's place (+45 s): the
        study would take a transaction never read for one without a trade."""
        led = Ledger()
        mint, curve = led.coin(7, T0, [(5.0 + 10 * i, key("e%d" % i), True, 10 ** 8) for i in range(8)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.null[sigs[2]] = "always"
        lines, s = w.fetch_coin(self.rpc(led, max_calls=6), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual((s["complete"], s["why"]), (False, "budget: calls"))
        self.assertEqual(s["covered_to"], led.sigs[curve][2]["blockTime"])
        self.assertEqual(s["nulls"], {"asked_again": 1, "recovered": 0, "still_missing": 0, "not_asked": 1})
        self.assertNotIn(sigs[2], {x["sig"] for x in lines})
        self.assertEqual(sum(1 for x in lines if x["t"] < s["covered_to"]), 2)       # the dev buy and sig 1 only

    def test_the_run_totals_add_up_the_coins_nulls(self):
        """The review's integrity F4: the coins' nulls are summed into the run's totals and its summary line (dropping
        them from the sum left every test green and the log at zeros)."""
        led = Ledger()
        coins = []
        for i in range(2):
            mint, curve = led.coin(120 + i, T0 + 1000 * i, [(3.0 + j, key("n%d" % j), True, 10 ** 7) for j in range(5)])
            sigs = [e["signature"] for e in led.sigs[curve]]
            led.null[sigs[1]] = 1
            led.null[sigs[3]] = "always" if i else 1
            coins.append((mint, curve, T0 + 1000 * i))
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, coins)
        rep = w.fetch(tapes, os.path.join(self.dir, "t"), window_s=600, rpc=self.rpc(led), tag="n", now=T0 + 10 ** 5,
                      say=lambda s: None)
        self.assertEqual(rep["totals"]["nulls"], {"asked_again": 4, "recovered": 3, "still_missing": 1,
                                                  "not_asked": 0})
        self.assertIn("nulls: 4 asked again, 3 recovered, 1 still missing, 0 not asked again", w.summary_text(rep))

    def test_the_cap_still_asks_the_waiting_nulls_again(self):
        """The review's integrity F3: at the per-coin cap the first asks stop, but a null waiting to be asked again is
        still asked (the cap is final: a null never asked again stayed a cut forever); and a cap reached after a hole
        still says "cap" (final: the review's decoder F1, 5000 calls a run on a coin that could never finish)."""
        led = Ledger()
        mint, curve = led.coin(99, T0, [(2.0 + 10 * i, key("k%d" % i), True, 10 ** 7) for i in range(30)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.null[sigs[2]] = 1
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=10)
        self.assertEqual(sum(1 for m, p in led.calls if m == "getTransaction" and p[0] == sigs[2]), 2)
        self.assertEqual((s["why"], s["covered_to"]), ("cap: 10 transactions", led.sigs[curve][10]["blockTime"]))
        self.assertEqual(s["nulls"], {"asked_again": 1, "recovered": 1, "still_missing": 0, "not_asked": 0})
        self.assertEqual((len(lines), sum(1 for x in lines if x["t"] < s["covered_to"])), (10, 10))
        self.assertTrue(w.is_done(s, 600, 120))
        led.null[sigs[2]] = 0
        led.txs[sigs[4]]["meta"] = None                                  # a hole before the cap
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=10)
        self.assertEqual((s["why"], s["covered_to"]), ("cap: 10 transactions; undecodable 1",
                                                      led.sigs[curve][4]["blockTime"]))
        self.assertTrue(w.is_done(s, 600, 120))

    def test_an_rpc_error_is_never_a_null_and_never_asked_again_in_a_loop(self):
        """The first probe: an RpcError was taken for a null (asked again, then "missing (null)"): 259 "nulls" were
        all -32015. Now a JSON-RPC error with a code is the node's answer (asked once, counted by its code); a call
        out of tries (no answer at all) is asked again like a null; a budget that ends before the ask again leaves it
        "not asked" and the coin covered up to it."""
        led = ScriptedLedger()
        trades = [(5.0 + i, key("e%d" % i), True, 10 ** 8) for i in range(6)]
        mint, curve = led.coin(6, T0, trades)
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.script[sigs[1]] = [rpc_error(-32009, "Slot 123 was skipped, or missing in long-term storage")]
        led.script[sigs[3]] = [(503, {}, b"")] * 2                     # out of tries once (tries=2), then the tx
        lines, s = w.fetch_coin(self.rpc(led, tries=2), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual(sum(1 for m, p in led.calls if m == "getTransaction" and p[0] == sigs[1]), 1)
        self.assertEqual(sum(1 for m, p in led.calls if m == "getTransaction" and p[0] == sigs[3]), 3)
        self.assertEqual((s["complete"], s["why"], s["errors"]), (False, "missing 1", {"-32009": 1}))
        self.assertEqual(s["nulls"], {"asked_again": 1, "recovered": 1, "still_missing": 0, "not_asked": 0})
        self.assertEqual(s["covered_to"], led.sigs[curve][1]["blockTime"])
        self.assertEqual(len(lines), 6)
        # a budget that ends before the ask again: not asked, covered up to it, "budget"
        led = Ledger()
        mint, curve = led.coin(7, T0, trades)
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.null[sigs[2]] = "always"
        lines, s = w.fetch_coin(self.rpc(led, max_calls=8), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual((s["complete"], s["why"]), (False, "budget: calls"))
        self.assertEqual(s["nulls"], {"asked_again": 1, "recovered": 0, "still_missing": 0, "not_asked": 1})
        self.assertEqual(s["covered_to"], led.sigs[curve][2]["blockTime"])
        self.assertEqual(s["_stop"].__class__, w.Budget)

    def test_an_undecodable_transaction_is_a_hole(self):
        """An undecodable transaction (no meta, a shape not understood) could hold a trade: the coin is cut there
        (covered_to, not complete, fetched again next run), never "complete" with a hole."""
        led = Ledger()
        mint, curve = led.coin(8, T0, [(5.0 + i, key("h%d" % i), True, 10 ** 8) for i in range(4)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.txs[sigs[3]]["meta"] = None
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600)
        self.assertEqual((s["complete"], s["why"], s["undecodable"]), (False, "undecodable 1", {"no meta": 1}))
        self.assertEqual(s["covered_to"], led.sigs[curve][3]["blockTime"])
        self.assertFalse(w.is_done(s))
        self.assertEqual(len(lines), 4)
        self.assertEqual((s["hole"], s["decoder"]), ({"sig": sigs[3], "pos": 3, "kind": "undecodable"},
                                                     w.DECODER_REV))

    def test_a_coin_with_the_same_hole_again_is_final(self):
        """The review's decoder F1: a coin whose hole is the chain's (a transaction the decoder never reads) came first
        again in every run's seeded order and was read from scratch before any new coin, forever. Now its fetches
        that read the whole window but that hole: the same first hole twice (or holes three times) and it is final,
        used by the study up to that hole; never a probe's, a budget's, another decoder's or a shorter window's."""
        led = ScriptedLedger()
        coins = []
        for i in range(4):
            mint, curve = led.coin(100 + i, T0 + 1000 * i, [(3.0 + j, key("p1w%d" % j), True, 10 ** 7)
                                                              for j in range(20)])
            coins.append((mint, curve, T0 + 1000 * i))
        first = w.sample([c[0] for c in coins], 10, 7)[0]
        curve1 = [c[1] for c in coins if c[0] == first][0]
        sigs = [e["signature"] for e in led.sigs[curve1]]
        t2 = v1(led.txs[sigs[5]])
        t2["version"] = 2                                               # undecodable on every run
        t2["transaction"]["message"]["accountKeys"][1] = curve1
        led.txs[sigs[5]] = t2
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, coins)
        out = os.path.join(self.dir, "trades")
        got, said = [], []
        for run in range(1, 6):                     # a budget of about 1.5 coins a run, the last one without
            rep = w.fetch(tapes, out, window_s=600, max_coins=10, seed=7,
                          rpc=self.rpc(led, max_calls=35 if run < 5 else None), tag="run%d" % run, now=T0 + 10 ** 5,
                          say=said.append)
            got.append([(c["mint"] == first, c["why"]) for c in rep["coins"]])
        self.assertEqual([g[0] for g in got[:2]], [(True, "undecodable 1")] * 2)      # twice, the same hole ...
        self.assertFalse(any(is_first for g in got[2:] for is_first, _ in g))        # ... then never again
        self.assertEqual(rep["final_with_holes"], 1)
        self.assertTrue(any("1 of them final with a hole" in x for x in said), said[-1])
        self.assertTrue(any(x.startswith("wallets · 1/") and "first hole: undecodable at place 5 of 21" in x
                            for x in said))
        summaries, _ = w.read_trades(out)
        self.assertEqual(sorted(m for m, ss in summaries.items() if any(s["complete"] for s in ss)),
                         sorted(c[0] for c in coins if c[0] != first))   # the others are finished
        self.assertTrue(w.holes_final(summaries[first], 600, 120))
        # the rule itself
        base = {"k": "coin", "complete": False, "window_s": 600.0, "t0": T0, "lo": T0 - 120.0,
                "decoder": w.DECODER_REV}

        def s_(why, sig="A", **kw):
            d = dict(base, why=why, hole={"sig": sig, "pos": 3, "kind": "missing"} if sig else None)
            d.update(kw)
            return d
        self.assertTrue(w.holes_final([s_("missing 1"), s_("undecodable 2")], 600, 120))      # the same first hole
        self.assertFalse(w.holes_final([s_("missing 1"), s_("missing 1", "B")], 600, 120))  # two different ones
        self.assertTrue(w.holes_final([s_("missing 1"), s_("missing 1", "B"), s_("missing 1", "C")], 600, 120))
        for other in (s_("missing 1", probe=True), s_("budget: calls (after missing 1)"),
                      s_("blocked: x (after missing 1)"), s_("missing 1", decoder=1), s_("missing 1", window_s=300.0),
                      s_("error: x"), s_("missing 1", complete=True)):
            self.assertFalse(w.holes_final([s_("missing 1"), other], 600, 120), other)
        self.assertFalse(w.holes_final([s_("missing 1"), s_("missing 1")], 900, 120))      # a longer window: again
        self.assertFalse(w.holes_final([], 600, 120))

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


class Versions(unittest.TestCase):
    """The first probe (run 46480564565): 942 of its 1173 calls were JSON-RPC -32015 (a v1 transaction, asked with
    maxSupportedTransactionVersion 0), each asked twice and lost; no coin came out complete."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wallets-test-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_32015_switches_the_version_once_and_says_so_in_full(self):
        led = ScriptedLedger()
        mint, curve = led.coin(70, T0, [(3.0 + i, key("v%d" % i), True, 10 ** 8) for i in range(6)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        for sg in sigs[2:5]:
            led.txs[sg] = v1(led.txs[sg])
            led.txs[sg]["transaction"]["message"]["accountKeys"][1] = curve
        said = []
        rpc = rpc_with(led, Clock(), tx_version=0, say=said.append)
        lines, s = w.fetch_coin(rpc, coin_dict(mint, curve, T0), window_s=600, note=said.append)
        self.assertTrue(s["complete"], s["why"])
        self.assertEqual((len(lines), s["versions"], s["errors"]), (7, {"0": 4, "1": 3}, {"-32015": 1}))
        self.assertEqual((rpc.tx_version, rpc.version_switch[:2]), (1, (0, 1)))
        gets = [p for m, p in led.calls if m == "getTransaction"]
        self.assertEqual([p[1]["maxSupportedTransactionVersion"] for p in gets], [0, 0, 0, 1, 1, 1, 1, 1])
        self.assertEqual([p[0] for p in gets], sigs[:3] + sigs[2:])    # the -32015 one asked again once, at once
        text = "\n".join(said)
        self.assertIn(AGAVE_32015 % (1, 1), text)                      # the node's whole message, never cut
        self.assertEqual(text.count("maxSupportedTransactionVersion 1 for the rest of the run (was 0"), 1)
        self.assertEqual(text.count("rpc · JSON-RPC error -32015 from getTransaction (1st of this code)"), 1)
        self.assertEqual(s["chain"][0], s["chain"][1])                 # the v1 trades chain with the v0 ones
        # the switch is spent: a later -32015 is undecodable, asked once, a hole (fetched again next run)
        led.txs[sigs[5]] = v1(led.txs[sigs[5]])
        led.txs[sigs[5]]["version"] = 2
        led.calls = []
        lines, s = w.fetch_coin(rpc, coin_dict(mint, curve, T0), window_s=600, note=said.append)
        self.assertEqual(sum(1 for m, p in led.calls if m == "getTransaction" and p[0] == sigs[5]), 1)
        self.assertEqual((s["complete"], s["why"], s["errors"]), (False, "undecodable 1", {"-32015": 1}))
        self.assertEqual(list(s["undecodable"]), ["transaction version 2 not served at maxSupportedTransactionVersion "
                                                  "1 (-32015)"])
        self.assertEqual((s["covered_to"], s["versions"]), (led.sigs[curve][5]["blockTime"], {"0": 3, "1": 3, "2": 1}))
        self.assertFalse(w.is_done(s))
        self.assertEqual((rpc.tx_version, len(lines)), (1, 6))

    def test_an_unknown_version_in_a_full_run_is_undecodable_and_its_structure_printed(self):
        """A node that names version 2: the run switches to it (once), the answer's shape is one the decoder does not
        know: undecodable (never a guessed trade), its structure in the log of a full run too, the summary says so."""
        led = ScriptedLedger()
        mint, curve = led.coin(71, T0, [(3.0, key("a"), True, 10 ** 8), (4.0, key("b"), True, 10 ** 8)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        t2 = v1(led.txs[sigs[1]])
        t2["version"] = 2
        t2["transaction"]["message"]["somethingNew"] = {"lanes": [1, 2]}
        led.txs[sigs[1]] = t2
        tapes = os.path.join(self.dir, "tapes")
        write_tapes(tapes, [(mint, curve, T0)])
        said = []
        rep = w.fetch(tapes, os.path.join(self.dir, "t"), window_s=600, rpc=rpc_with(led, Clock()), tag="v2",
                      now=T0 + 10 ** 5, say=said.append)
        text = "\n".join(said)
        self.assertIn("maxSupportedTransactionVersion 2 for the rest of the run (was 1", text)
        (c,) = rep["coins"]
        self.assertEqual((c["complete"], c["why"]), (False, "undecodable 1"))
        self.assertEqual(c["undecodable"], {"transaction version 2 (unknown to the decoder)": 1})
        sk = [x for x in said if "skeleton · version 2" in x]
        self.assertEqual(len(sk), 1)
        self.assertIn("somethingNew {lanes}", sk[0])
        self.assertIsNone(BLOB.search(sk[0].split(": ", 1)[1]), sk[0])
        summ = w.summary_text(rep)
        for part in ("versions v0 2, v2 1", "undecodable: transaction version 2 (unknown to the decoder) 1",
                     "maxSupportedTransactionVersion 2 (switched from 1 by the node's -32015)", "rpc -32015 1"):
            self.assertIn(part, summ)

    def test_the_probe_prints_the_structure_of_the_first_two_of_each_version(self):
        led = ScriptedLedger()
        mint, curve = led.coin(72, T0, [(3.0 + i, key("s%d" % i), True, 10 ** 8) for i in range(7)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        for sg in sigs[1:5]:
            led.txs[sg] = v1(led.txs[sg])
        tapes = os.path.join(self.dir, "tapes")
        write_tapes(tapes, [(mint, curve, T0)])
        said = []
        rep = w.fetch(tapes, os.path.join(self.dir, "t"), window_s=600, probe=1, rpc=rpc_with(led, Clock()),
                      tag="p", now=T0 + 10 ** 5, say=said.append)
        sk = [x for x in said if "skeleton · " in x]
        self.assertEqual([x.split("skeleton · ")[1].split(" · ")[0] for x in sk],
                         ["version 0", "version 1", "version 1", "version 0"])
        for x in sk:
            self.assertIsNone(BLOB.search(x), x)
            self.assertIn("accountKeys 3 ([1 str])", x)
        self.assertTrue(any(" v1 slot " in x and "event_cpi BUY" in x for x in said))
        self.assertTrue(any("8 transactions (v0 4, v1 4), 8 trades, 1 pages, 9 calls in " in x for x in said), said)
        self.assertEqual(rep["totals"]["versions"], {"0": 4, "1": 4})
        self.assertIn("nulls: 0 asked again, 0 recovered, 0 still missing, 0 not asked again", w.summary_text(rep))
        self.assertEqual(rep["totals"]["complete"], 1)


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
        for part in ("calls/s, getTransaction mean 0 s p50 0 s p90 0 s (limiter-bound: one connection 3.0/s, the "
                     "limiter 3.0/s now)", "limits 30/60 (lowest 30/60) per 10 s", "calls a coin"):
            self.assertIn(part, w.pace_text(p))
        self.assertTrue(any(x.startswith("rpc · at the end: +") for x in said), said[-3:])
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
                        ["fetch", "--tapes", "x", "--out", "y", "--tx-version", "256"],
                        ["fetch", "--tapes", "x", "--out", "y", "--tx-version", "-1"],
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
        self.assertEqual(job["env"]["PYTHONUNBUFFERED"], "1")           # the log's timestamps are the lines' own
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
                     'PYTHONUNBUFFERED: "1"', 'PYTHONDONTWRITEBYTECODE: "1"',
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
