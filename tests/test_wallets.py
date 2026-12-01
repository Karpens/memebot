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
import time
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

    def test_event_check_names_the_check_and_agrees_with_the_parser(self):
        """The probe of run 46510588267: one hole said "a TradeEvent of the mint that does not parse (2)" and nothing
        more. event_check says which check fails (too short, is_buy, the reserves); it refuses exactly what
        parse_trade_event refuses, on every blob; the decoder keeps the hole's blobs (its "bad") for the log."""
        c = Curve()
        sol, tok = c.buy(10 ** 9)
        ev = event(MINT, key("s"), True, sol, tok, c)
        self.assertIsNone(w.event_check(ev))
        side = bytearray(ev)
        side[56] = 2
        nosol = bytearray(ev)
        nosol[97:105] = b"\0" * 8
        notok = bytearray(ev)
        notok[105:113] = b"\0" * 8
        for raw, want in ((ev[:100], "too short: 100 bytes, EVENT_LEN 129"),
                          (bytes(side), "is_buy byte 0x02 at offset 56 (not 0 or 1)"),
                          (bytes(nosol), "virtual SOL reserves 0 (offsets 97 / 105)"),
                          (bytes(notok), "virtual token reserves 0 (offsets 97 / 105)"),
                          (b"\x01" * 140, "not a TradeEvent (discriminator 0101010101010101)")):
            self.assertEqual(w.event_check(raw), want)
            self.assertIsNone(w.parse_trade_event(raw))
        rng = random.Random(5)
        for _ in range(3000):                          # the two agree on any blob
            b = bytearray(ev[:rng.choice((8, 40, 100, 128, 129, 129, 160))])
            for _ in range(rng.randint(0, 3)):
                if len(b) > 8:
                    b[rng.randrange(8, len(b))] = rng.choice((0, 1, 2, 255))
            if rng.random() < 0.3 and len(b) >= 113:
                b[97 + 8 * rng.randint(0, 1):105 + 8 * rng.randint(0, 1)] = b"\0" * 8
            self.assertEqual(w.event_check(bytes(b)) is None, w.parse_trade_event(bytes(b)) is not None, bytes(b).hex())
        f = w.event_fields(bytes(side))
        self.assertEqual((f["mint"], f["is_buy_byte"], f["vsol"], f["bytes_after"], f["length"]),
                         (MINT, 2, c.vsol, 0, 129))
        self.assertEqual(w.event_fields(ev[:60]), {"length": 60, "mint": MINT, "sol": sol, "tok": tok,
                                                   "is_buy_byte": 1})
        self.assertEqual(w.hexdump(b"\xab" * 400), "ab" * 300 + " ... (+100 bytes)")
        self.assertEqual(w.hexdump(b"\x01\x02"), "0102")
        d = w.decode_tx(v1(tx([ev, bytes(side)])), MINT, key("curve"))
        self.assertEqual((d["kind"], [(p, bytes(r)) for p, r in d["bad"]]),
                         ("undecodable", [("event_cpi", bytes(side))]))
        d = w.decode_tx(v1(tx([bytes(side)], mode="log")), MINT, key("curve"))
        self.assertEqual([p for p, _ in d["bad"]], ["event_log"])
        self.assertEqual(w.decode_tx(v1(tx([ev])), MINT)["bad"], [])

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


class StatedNode(object):
    """The public node of run 46510588267, made up: every request (a 429 too) counted in sliding 10 s windows, per
    method and in all, a 429 (Retry-After 10, the node's JSON body) above `limit` of a method or `rps` in all, and
    its limits stated in the headers of EVERY answer (quiet: none: the node our limiter knew before). jitter: each
    request arrives up to that many seconds late (the network): two of our calls 1.1 s apart can arrive closer."""

    def __init__(self, clk, limit=10, rps=250, latency=0.3, jitter=0.0, quiet=False, seed=3):
        self.clk, self.limit, self.rps, self.lat, self.jit, self.quiet = clk, limit, rps, latency, jitter, quiet
        self.rng = random.Random(seed)
        self.by = collections.defaultdict(collections.deque)
        self.all = collections.deque()
        self.log = []                                   # (arrival, method, 429?, method remaining)

    def __call__(self, body):
        req = json.loads(body)
        m = req["method"]
        arr = self.clk() + self.rng.uniform(0.0, self.jit)
        for q in (self.all, self.by[m]):
            while q and q[0] <= arr - 10.0:
                q.popleft()
        self.by[m].append(arr)
        self.all.append(arr)
        n_m, n_all = len(self.by[m]), len(self.all)
        over = n_m > self.limit or n_all > self.rps
        self.clk.t += self.lat
        self.log.append((arr, m, over, self.limit - n_m))
        hd = {} if self.quiet else {
            "x-ratelimit-method-limit": str(self.limit), "x-ratelimit-method-remaining": str(self.limit - n_m),
            "x-ratelimit-rps-limit": str(self.rps), "x-ratelimit-rps-remaining": str(self.rps - n_all),
            "x-ratelimit-conn-limit": "40", "x-ratelimit-conn-remaining": "39", "x-ratelimit-tier": "free",
            "x-ratelimit-endpoint-limit": "unlimited", "content-type": "application/json"}
        if over:
            hd["retry-after"] = "10"
            return 429, hd, b'{"jsonrpc":"2.0","error":{"code": 429,"message":"Too many requests for a specific RPC ' \
                            b'call"}, "id": 1 }'
        return 200, hd, answer({"slot": 1}, req["id"])[2]


class Headers(unittest.TestCase):
    """The node's own word on its limits (x-ratelimit-*, every answer): the probe of run 46510588267 learned a ceiling
    of 11 by 100 x 429 (each a 10 s Retry-After: 14 % of the run in backoff) from a node that said "method-limit 10"
    in every answer. Now its stated limit less 1 is met, spread evenly: about 0.9 getTransaction a second, no 429."""

    PROBE = {"access-control-allow-origin": "*", "retry-after": "10", "x-ratelimit-conn-limit": "40",
             "x-ratelimit-conn-remaining": "39", "x-ratelimit-connrate-limit": "40",
             "x-ratelimit-connrate-remaining": "39", "x-ratelimit-endpoint-limit": "unlimited",
             "x-ratelimit-endpoint-remaining": "-19313", "x-ratelimit-method-limit": "10",
             "x-ratelimit-method-remaining": "-1", "x-ratelimit-pubsub-limit": "5", "x-ratelimit-rps-limit": "250",
             "x-ratelimit-rps-remaining": "239", "x-ratelimit-tier": "free", "x-rpc-node": "pit186"}

    def test_the_headers_are_read_from_the_probes_429(self):
        self.assertEqual(w.rate_headers(self.PROBE), {"method_limit": 10, "method_remaining": -1, "rps_limit": 250,
                                                      "rps_remaining": 239, "conn_limit": 40, "conn_remaining": 39,
                                                      "tier": "free"})
        self.assertEqual(w.rate_headers({"X-RateLimit-Method-Limit": " 7 "}), {"method_limit": 7})
        for junk in ({}, None, "x", {"content-type": "application/json"}, {"x-ratelimit-method-limit": "unlimited"},
                     {"x-ratelimit-method-limit": "0"}, {"x-ratelimit-method-limit": "-3"},
                     {"x-ratelimit-rps-limit": "1e3"}, {"x-ratelimit-method-limit": "9" * 12}):
            self.assertEqual(w.rate_headers(junk), {}, junk)
        self.assertEqual(w.rate_headers({"x-ratelimit-method-remaining": "-4"}), {"method_remaining": -4})

    def run_node(self, minutes=60, **kw):
        clk = Clock()
        said = []
        node = StatedNode(clk, **kw)
        lim = w.RateLimiter(per_ip=60, per_method=36, clock=clk, sleep=clk.sleep)       # the CLI's defaults
        rpc = w.Rpc("https://rpc.example", transport=node, limiter=lim, clock=clk, sleep=clk.sleep,
                    max_s=minutes * 60.0, say=said.append)
        i = 0
        with self.assertRaises(w.Budget):
            while True:
                i += 1
                try:
                    rpc.call("getSignaturesForAddress" if i % 10 == 0 else "getTransaction", ["s"])
                except w.RpcError:
                    pass
        n429 = sum(1 for x in node.log if x[2])
        tx_s = sum(1 for x in node.log if x[1] == "getTransaction" and not x[2]) / (minutes * 60.0)
        return rpc, lim, node, said, n429, tx_s

    def test_a_stated_limit_of_10_is_met_with_no_429(self):
        """An hour against a node that answers 429 above 10 calls of a method in 10 s and says so in every answer's
        headers, with our CLI defaults (36 / 60): no 429 at all, 0.9 getTransaction a second (9 in 10 s, spread
        evenly), the other method within its own 9; with up to 0.5 s of network jitter too (the node then counts 10
        now and then, says "0 left", and our next call of the method waits for our oldest to leave its window: the
        even spacing already does, no wait is added). The same node stating nothing: the 429s our limiter learned by
        (about one a minute, the probe's 100 in 2 h) and a slower pace."""
        for jitter in (0.0, 0.5):
            rpc, lim, node, said, n429, tx_s = self.run_node(jitter=jitter)
            self.assertEqual(n429, 0, jitter)
            self.assertAlmostEqual(tx_s, 0.9, delta=0.01)
            self.assertEqual((lim.limit_for("getTransaction"), lim.limit_for("getSignaturesForAddress"),
                              lim.ip_limit()), (9, 9, 60))
            self.assertEqual((lim.per_method, lim.per_ip, lim.slowed), (36, 60, 0))     # no cut: no 429
            self.assertEqual(lim.stated, {"getTransaction": 10, "getSignaturesForAddress": 10})
            self.assertEqual((lim.stated_ip, lim.conn_limit, lim.tier), (250, 40, "free"))
            self.assertLess(lim.held, 1.0)
            if jitter:
                self.assertGreater(lim.holds, 100)                      # "0 left" heard ...
                self.assertEqual(min(x[3] for x in node.log), 0)        # ... never one over
            ticks = [x for x in said if x.startswith("rpc · +")]
            self.assertIn("the node states: getSignaturesForAddress 10 a window", ticks[-1])
            self.assertRegex(ticks[-1], r"getTransaction 10 a window \([01] left\) -> ours at most 9 \(now 9\); all "
                                        r"methods 250 a window \(\d+ left\) -> ours 60")
            self.assertIn("40 connections (we use 1); tier free", ticks[-1])
            self.assertIn("a window of 10 s: assumed", ticks[-1])
            self.assertIn("the limiter allows 0.9/s now", ticks[-1])
            st = rpc.stats()
            self.assertEqual((st["stated"], st["stated_ip"], st["n429"], st["effective"]["getTransaction"]),
                             ({"getTransaction": 10, "getSignaturesForAddress": 10}, 250, 0, 9))
            p = w.pace([{"calls": 10, "txs": 9}], rpc, 1000.0, 5)
            self.assertEqual(p["limits"], [9, 60, 9, 60])
        # said once a method when first heard, never again while they stay the same
        lines = [x for x in said if "the node states its limits" in x]
        self.assertEqual(len(lines), 2)
        self.assertIn("rpc · the node states its limits (getTransaction 10 first heard; all methods 250 first heard; "
                      "connections 40 first heard; tier free first heard, on a getTransaction answer at +0.3 s): "
                      "getTransaction 10 a window -> ours at most 9 (now 9)", lines[0])
        self.assertIn("(getSignaturesForAddress 10 first heard, on a getSignaturesForAddress answer", lines[1])
        rpc, lim, node, said, n429, tx_s = self.run_node(quiet=True)
        self.assertGreater(n429, 20)                                    # what the probe met: found by 429s
        self.assertLess(tx_s, 0.85)
        self.assertEqual((lim.stated, lim.stated_ip, lim.holds), ({}, None, 0))
        self.assertFalse(any("node states" in x for x in said))

    def test_a_stated_rps_limit_under_ours_binds(self):
        """The review's tests F7: every test above states an rps limit (250, 1000) far above our 60, so ip_limit
        ignoring it passed them all. A node stating 20 in all (and 100 a method): ours is 19 a window, no 429, and the
        node never counts more than 19 of our calls in any 10 s."""
        rpc, lim, node, said, n429, tx_s = self.run_node(minutes=10, limit=100, rps=20)
        self.assertEqual((n429, lim.ip_limit(), lim.stated_ip), (0, 19, 20))
        arr = sorted(x[0] for x in node.log)
        self.assertGreater(len(arr), 500)                               # about 1.9 a second for 600 s
        self.assertLessEqual(max(sum(1 for b in arr if a - 10.0 < b <= a) for a in arr), 19)

    def test_a_stated_remaining_of_0_waits_for_our_oldest_call(self):
        """A remaining <= 0 (the node counts its window full) holds the next call of that method until OUR oldest
        call of it in the window is 10 s old; another method is not held (rps: every method is)."""
        clk = Clock()
        hd = lambda r: {"x-ratelimit-method-limit": "100", "x-ratelimit-method-remaining": str(r)}
        script = [(200, hd(5), answer(1)[2]), (200, hd(4), answer(1)[2]), (200, hd(0), answer(1)[2])] + \
            [answer(1)] * 3
        rpc = rpc_with(Scripted(script), clk, per_ip=60, per_method=36)
        times = []
        for m in ("getTransaction",) * 3 + ("getSignaturesForAddress", "getTransaction"):
            rpc.call(m, ["x"])
            times.append(clk.t)
        first = times[0]
        self.assertAlmostEqual(times[3] - times[2], 10.0 / 60, delta=1e-6)     # the other method: not held
        self.assertAlmostEqual(times[4], first + 10.0, delta=1e-6)              # our oldest getTransaction + 10 s
        self.assertEqual(rpc.limiter.holds, 1)
        # what the hold added: past our own next slot (the 3rd call + 10 / 36 s, the 4th + 10 / 60 s)
        self.assertAlmostEqual(rpc.limiter.held, 10.0 - (2 * 10.0 / 36 + 2 * 10.0 / 60), delta=1e-6)
        self.assertEqual(rpc.limiter.limit_for("getTransaction"), 36)          # a stated 100: our 36 binds
        clk = Clock()
        rps0 = {"x-ratelimit-rps-limit": "250", "x-ratelimit-rps-remaining": "0"}
        rpc = rpc_with(Scripted([answer(1), (200, rps0, answer(1)[2])]), clk, per_ip=60, per_method=36)
        rpc.call("getTransaction", ["x"])
        t1 = clk.t
        rpc.call("getBlock", [1])
        rpc.call("getSignaturesForAddress", ["c"])                               # any method waits
        self.assertAlmostEqual(clk.t, t1 + 10.0, delta=1e-6)

    def test_a_node_that_states_nothing_is_met_as_before(self):
        """No x-ratelimit-* header (or only garbage): nothing stated, the limits are the slow-start / congestion-
        avoidance ones exactly as before (the timeline tests above run unchanged), never a "node states" line; a
        stated limit above the configured one never raises ours; one that changes is said and followed; a 429 on a
        node that states its limits still waits its Retry-After and says the stated limit."""
        clk = Clock()
        said = []
        junk = {"x-ratelimit-method-limit": "unlimited", "x-ratelimit-tier": "", "content-type": "x"}
        rpc = rpc_with(Scripted([(200, junk, answer(1)[2])] * 5), clk, per_ip=60, per_method=36, say=said.append)
        for _ in range(5):
            rpc.call("getTransaction", ["x"])
        lm = rpc.limiter
        self.assertEqual((lm.stated, lm.stated_ip, lm.limit_for("getTransaction"), lm.ip_limit(), lm.stated_text()),
                         ({}, None, 36, 60, ""))
        self.assertNotIn("the node states", rpc.pace_line())
        self.assertFalse(any("node states" in x for x in said))
        lim = w.RateLimiter(per_ip=60, per_method=36, clock=clk, sleep=clk.sleep)
        lim.slow()
        self.assertEqual((lim.limit_for("getTransaction"), lim.ip_limit()), (lim.per_method, lim.per_ip))
        self.assertEqual(lim.learn("getTransaction", {"method_limit": 100, "rps_limit": 1000}),
                         ["getTransaction 100 first heard", "all methods 1000 first heard"])
        self.assertEqual((lim.limit_for("getTransaction"), lim.cap_for("getTransaction"), lim.ip_limit()),
                         (25, 36, 42))                                  # never above ours (here: after a cut)
        self.assertEqual(lim.learn("getTransaction", {"method_limit": 100}), [])
        self.assertEqual(lim.learn("getTransaction", {"method_limit": 5}), ["getTransaction 100 -> 5"])
        self.assertEqual(lim.limit_for("getTransaction"), 4)
        self.assertEqual(lim.learn("getTransaction", {"method_limit": 1}), ["getTransaction 5 -> 1"])
        self.assertEqual(lim.limit_for("getTransaction"), 1)            # never under 1
        self.assertEqual(lim.limit_for("getBlock"), 25)                 # a method it states nothing for
        # a 429 from a node that states its limits: its Retry-After, the line says the stated limit
        clk = Clock()
        said = []
        st = {"x-ratelimit-method-limit": "10", "x-ratelimit-method-remaining": "-1", "retry-after": "10"}
        rpc = rpc_with(Scripted([(429, st, b"{}"), answer(1)]), clk, say=said.append)
        self.assertEqual(rpc.call("getTransaction", ["x"]), 1)
        self.assertIn(10.0, clk.slept)
        (line,) = [x for x in said if "429 #" in x]
        self.assertIn("getTransaction at most 9 per 10 s by the node's stated 10", line)
        self.assertEqual(rpc.stats()["first_429"][0]["node"]["method_remaining"], -1)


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
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=5000)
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
        self.assertEqual(s["hole"], {"sig": sigs[4], "pos": 4, "kind": "missing", "slot": led.sigs[curve][4]["slot"]})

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
        still says "cap", but it is final only through holes_final (the review's wallets W1: the trades between the
        hole and the cap were read and thrown away for good, and a decoder fix never read the coin again; at a cap of
        200 a try costs about 200 calls and holes_final bounds the tries, so the decoder F1's 5000 calls a run forever
        no longer applies)."""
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
        self.assertFalse(w.is_done(s, 600, 120))
        self.assertFalse(w.holes_final([s], 600, 120))                   # once: read again
        self.assertTrue(w.holes_final([s] * w.HOLE_SAME, 600, 120))      # the same hole again: final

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
        self.assertEqual((s["hole"], s["decoder"]), ({"sig": sigs[3], "pos": 3, "kind": "undecodable",
                                                      "slot": led.sigs[curve][3]["slot"]}, w.DECODER_REV))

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

    def test_a_hole_before_the_cap_is_final_only_through_holes_final(self):
        """The review's wallets W1: 300 trades 0.5 s apart, the 12th transaction always null. Under a cap of 200 its
        summary says "cap: 200 transactions; missing 1" and covered_to the hole; is_done took that as final at once,
        so the trades read between the hole and the cap were thrown away for good and a decoder fix (DECODER_REV)
        never read the coin again. Now the hole decides through holes_final, as for an uncapped coin: read again until
        the same hole came HOLE_SAME times (under this cap, by this decoder); a budget's "(after missing N)" never
        counts. The same coin at 5000: "missing 1", read again, as before."""
        led = Ledger()
        mint, curve = led.coin(140, T0, [(2.0 + 0.5 * i, key("w1-%d" % i), True, 10 ** 7) for i in range(300)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        led.null[sigs[11]] = "always"
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=200)
        self.assertEqual((s["why"], s["covered_to"]), ("cap: 200 transactions; missing 1",
                                                      led.sigs[curve][11]["blockTime"]))
        self.assertEqual((len(lines), sum(1 for x in lines if x["t"] < s["covered_to"])), (200, 11))
        self.assertEqual(s["hole"]["sig"], sigs[11])
        self.assertFalse(w.is_done(s, 600, 120, 200))                    # was True: final at the hole
        self.assertFalse(w.holes_final([s], 600, 120, 200))             # once: read again
        self.assertTrue(w.holes_final([s] * w.HOLE_SAME, 600, 120, 200))
        self.assertFalse(w.holes_final([s] * w.HOLE_SAME, 600, 120, 100))       # another cap's tries: not this run's
        self.assertFalse(w.holes_final([dict(s, decoder="an-older-rev")] * 3, 600, 120, 200))   # a fix reads it
        self.assertFalse(w.holes_final([dict(s, why="budget: time (after missing 1)", cap=None)] * 3, 600, 120, 200))
        self.assertTrue(w.is_done(dict(s, why="cap: 200 transactions"), 600, 120, 200))  # the cap alone: final
        lines, s5 = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=5000)
        self.assertEqual((s5["why"], s5["max_tx"]), ("missing 1", 5000))
        self.assertFalse(w.is_done(s5, 600, 120, 5000))
        # through fetch(): read again in the next run, then final with the same hole twice
        tapes, out = os.path.join(self.dir, "tapes"), os.path.join(self.dir, "trades")
        write_tapes(tapes, [(mint, curve, T0)])
        quiet = lambda x: None
        picked = []
        for tag in ("r1", "r2", "r3"):
            rep = w.fetch(tapes, out, window_s=600, max_tx=200, rpc=self.rpc(led), tag=tag, now=T0 + 10 ** 5,
                          say=quiet)
            picked.append(rep["picked"])
        self.assertEqual(picked, [1, 1, 0])
        self.assertEqual(rep["final_with_holes"], 1)

    def test_another_caps_hole_tries_never_make_a_coin_final_for_this_cap(self):
        """The audit of the wallets W1 fix: holes_final(..., max_tx) at both of fetch()'s call sites. 300 trades, the
        12th transaction always null: two runs at 5000 read it "missing 1" with the same first hole (final at 5000),
        then a run at 200. Those two tries are another cap's (their reads hold buys past the 200th, the study at N 200
        leaves them out), so the run at 200 reads the coin (picked 1, final_with_holes 0: the done set's call site;
        without max_tx there it was final with no read under 200, lost to the study for good, "fetched under another
        cap"), and its own read with the hole is one try under 200, not the third (the loop's call site: the chain's
        done count leaves it out); the same hole twice under 200 is final."""
        led = Ledger()
        mint, curve = led.coin(142, T0, [(2.0 + 0.5 * i, key("w1c-%d" % i), True, 10 ** 7) for i in range(300)])
        led.null[led.sigs[curve][11]["signature"]] = "always"
        tapes, out = os.path.join(self.dir, "tapes"), os.path.join(self.dir, "trades")
        write_tapes(tapes, [(mint, curve, T0)])
        quiet = lambda x: None

        def go(tag, max_tx):
            return w.fetch(tapes, out, window_s=600, max_tx=max_tx, rpc=self.rpc(led), tag=tag, now=T0 + 10 ** 5,
                           say=quiet)
        r = go("a", 5000)
        self.assertEqual((r["picked"], r["coins"][0]["why"], r["done_total"]), (1, "missing 1", 0))
        r = go("b", 5000)
        self.assertEqual((r["picked"], r["coins"][0]["why"], r["done_total"]), (1, "missing 1", 1))
        r = go("b2", 5000)
        self.assertEqual((r["picked"], r["final_with_holes"]), (0, 1))     # final at 5000
        r = go("c", 200)
        self.assertEqual((r["picked"], r["final_with_holes"], r["done_before"]), (1, 0, 0))
        self.assertEqual(r["coins"][0]["why"], "cap: 200 transactions; missing 1")
        self.assertEqual((r["done_total"], r["left"]), (0, 1))             # one try under 200, not the third
        r = go("d", 200)
        self.assertEqual((r["picked"], r["done_total"], r["left"]), (1, 1, 0))     # the same hole twice under 200
        r = go("e", 200)
        self.assertEqual((r["picked"], r["final_with_holes"]), (0, 1))

    def test_the_cap_is_this_runs_through_fetch(self):
        """The review's tests F7 and stats F4: the cap-aware done set through fetch() itself. A coin cut at 5 is done
        for a run at 5 (no call), fetched again by a run at 50 (complete: 31 transactions); a coin read complete at
        50 is not done for a run at 5 (its buys past the 5th are another rule), so the chain's done_total counts only
        the reads under this run's cap."""
        led = Ledger()
        mint, curve = led.coin(141, T0, [(2.0 + i, key("f7-%d" % i), True, 10 ** 7) for i in range(30)])
        tapes, out = os.path.join(self.dir, "tapes"), os.path.join(self.dir, "trades")
        write_tapes(tapes, [(mint, curve, T0)])
        quiet = lambda x: None

        def go(tag, max_tx, folder=out):
            return w.fetch(tapes, folder, window_s=600, max_tx=max_tx, rpc=self.rpc(led), tag=tag, now=T0 + 10 ** 5,
                           say=quiet)
        r = go("a", 5)
        self.assertEqual((r["fetched"], r["done_total"], r["coins"][0]["why"]), (1, 1, "cap: 5 transactions"))
        n_calls = len(led.calls)
        r = go("b", 5)
        self.assertEqual((r["picked"], r["done_total"], r["left"]), (0, 1, 0))
        self.assertEqual(len(led.calls), n_calls)                        # nothing asked again
        r = go("c", 50)
        self.assertEqual((r["picked"], r["fetched"], r["done_before"]), (1, 1, 0))
        with open(os.path.join(out, "c", "trades.jsonl")) as fh:
            got = [json.loads(x) for x in fh]
        self.assertEqual(sum(1 for x in got if x["k"] == "trade"), 31)
        self.assertEqual(got[-1]["complete"], True)
        out2 = os.path.join(self.dir, "trades2")
        go("d", 50, out2)
        r = go("e", 5, out2)
        self.assertEqual((r["picked"], r["done_before"], r["coins"][0]["why"]), (1, 0, "cap: 5 transactions"))

    def test_the_per_coin_cap(self):
        led = Ledger()
        mint, curve = led.coin(4, T0, [(2.0 + i, key("c%d" % i), True, 10 ** 7) for i in range(30)])
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=10)
        self.assertEqual((s["complete"], s["why"], len(lines)), (False, "cap: 10 transactions", 10))
        self.assertEqual(s["covered_to"], led.sigs[curve][10]["blockTime"])
        self.assertTrue(w.is_done(s))                    # a retry would stop at the same cap
        self.assertEqual(w.DEFAULTS["max_tx"], 200)       # the probe's 25 coins: about 65 calls a coin, not 1100

    def test_the_cap_reads_the_oldest_first_never_counts_a_failed_one_and_never_ends_inside_a_second(self):
        """The cap is a rule a live copier can follow ("copy only buys among a coin's first N transactions"): the
        window's oldest first, a failed signature (its err in the list) never fetched and never counted, and never
        half a second (blockTime is whole seconds; the node's order within a slot is its own): past the N-th, the
        others of its second are read too, and covered_to is the next second with a transaction: every one that did
        not fail before it was read."""
        led = Ledger()
        rows = [(1.0 + i, key("o%d" % i), True, 10 ** 7) for i in range(8)]                 # +1 .. +8 s
        rows += [(9.0 + 0.1 * j, key("q%d" % j), True, 10 ** 7) for j in range(4)]           # four in the second +9 s
        rows += [(12.0 + i, key("z%d" % i), True, 10 ** 7) for i in range(10)]               # +12 s on
        mint, curve = led.coin(130, T0, rows, failed=(2, 5, 13))                            # +3 s, +6 s, +13 s fail
        entries = led.sigs[curve]
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=10)
        gets = [p[0] for m, p in led.calls if m == "getTransaction"]
        ok = [e for e in entries if e["err"] is None]
        self.assertEqual(gets, [e["signature"] for e in ok[:11]])  # the 10 oldest that did not fail + the rest of +9 s
        slots = [next(e["slot"] for e in entries if e["signature"] == g) for g in gets]
        self.assertEqual(slots, sorted(slots))                     # in time order
        self.assertEqual((s["why"], s["complete"], s["failed_tx"], len(lines)), ("cap: 10 transactions", False, 3, 11))
        self.assertEqual(s["cap"], {"n": 10, "t": T0 + 9, "rest": 1, "whole": True, "next_t": T0 + 12, "unread": 9})
        self.assertEqual(s["tx_kinds"]["failed"], 3)                      # the one past the cap too
        self.assertEqual(s["covered_to"], T0 + 12)
        read = {x["sig"] for x in lines}
        self.assertEqual(sorted(e["signature"] for e in ok if e["blockTime"] < s["covered_to"]), sorted(read))
        self.assertTrue(all(x["t"] < s["covered_to"] for x in lines))     # nothing read is dropped by the study
        self.assertTrue(w.is_done(s, 600, 120) and w.is_done(s, 600, 120, 10))
        self.assertFalse(w.is_done(s, 600, 120, 20))                      # a run with a higher cap reads it again
        self.assertFalse(w.is_done(s, 600, 120, 5))                       # ... and one with a lower cap (the stats F4)
        self.assertEqual((s["max_tx"], s["txs"]), (10, 11))               # the cap it was read under, in the summary
        whole = dict(s, complete=True, why=None, cap=None)               # complete under the cap 10, 11 read
        self.assertTrue(w.is_done(whole, 600, 120, 10))
        self.assertFalse(w.is_done(whole, 600, 120, 5))                   # buys past the 5th: another rule
        # study/R2: another cap's read is another run's, quiet or busy: never kept by its activity (its txs)
        self.assertFalse(w.is_done(whole, 600, 120, 5000))
        old = {k: v for k, v in whole.items() if k != "max_tx"}           # an older summary says no cap
        self.assertFalse(w.is_done(old, 600, 120, 10))                    # 11 read: a cap of 10 might have cut it
        self.assertFalse(w.is_done(dict(old, txs=10), 600, 120, 10) or w.is_done(old, 600, 120, 11))
        self.assertIn("(the cap's second +9 s, +1 read to its end; covered to +12 s; 9 that did not fail not read)",
                      w._cap_text(s))
        # the N-th one alone in its second: no rest, the next second is the cut
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=6)
        self.assertEqual((s["cap"]["rest"], s["cap"]["t"], s["covered_to"], len(lines)), (0, T0 + 7, T0 + 8, 6))
        # past the N-th only failed ones and its own second: nothing was cut, complete
        led2 = Ledger()
        mint2, curve2 = led2.coin(131, T0, [(1.0, key("a"), True, 10 ** 7), (2.0, key("b"), True, 10 ** 7),
                                            (2.2, key("c"), True, 10 ** 7), (5.0, key("d"), True, 10 ** 7)],
                                  failed=(3,))
        lines, s = w.fetch_coin(self.rpc(led2), coin_dict(mint2, curve2, T0), window_s=600, max_tx=3)
        self.assertEqual((s["complete"], s["why"], s["cap"], len(lines), s["failed_tx"]), (True, None, None, 4, 1))

    def test_a_cap_second_over_the_bound_is_dropped_whole(self):
        """A second holding more than N more past the N-th (no coin seen comes near; the bound keeps a coin's cost
        at 2 N): the cut falls at that second (covered_to its blockTime): what was read of it is in the file, the
        study's "before covered_to" drops it whole, never half of it."""
        led = Ledger()
        rows = [(1.0, key("a"), True, 10 ** 7)] + [(2.0 + 0.05 * j, key("b%d" % j), True, 10 ** 7) for j in range(10)]
        mint, curve = led.coin(132, T0, rows)
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=3)
        self.assertEqual(s["cap"], {"n": 3, "t": T0 + 2, "rest": 3, "whole": False, "next_t": T0 + 2, "unread": 6})
        self.assertEqual((s["covered_to"], len(lines)), (T0 + 2, 6))
        self.assertEqual(sum(1 for x in lines if x["t"] < s["covered_to"]), 2)        # the dev buy and +1 s
        self.assertEqual(sum(1 for m, _ in led.calls if m == "getTransaction"), 6)
        self.assertIn("over the bound, that second dropped whole", w._cap_text(s))

    def test_the_cap_counts_only_the_oldest_across_pages(self):
        """2400 signatures, two of three failed (a sniped coin): three pages, and the cap reads the oldest ten that did
        not fail (and the rest of the tenth's second), never a newer one first."""
        led = Ledger()
        rows = [(1.0 + 0.2 * i, key("p%d" % (i % 50)), True, 10 ** 6) for i in range(2400)]
        mint, curve = led.coin(133, T0, rows, failed=[i for i in range(2400) if i % 3])
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, max_tx=10)
        self.assertEqual(s["pages"], 3)
        ok = [e for e in led.sigs[curve] if e["err"] is None]
        n = 10 + sum(1 for e in ok[10:] if e["blockTime"] == ok[9]["blockTime"])
        self.assertEqual([p[0] for m, p in led.calls if m == "getTransaction"], [e["signature"] for e in ok[:n]])
        self.assertEqual((s["failed_tx"], s["covered_to"], s["cap"]["unread"]), (1600, ok[n]["blockTime"],
                                                                              len(ok) - n))

    def spoil(self, led, sig, how):
        """A ledger transaction's TradeEvent made one that does not parse (how: short, side, vsol, long, unresolved:
        its program index past the keys) -> the blob."""
        ins = led.txs[sig]["meta"]["innerInstructions"][0]["instructions"][0]
        raw = w.b58decode(ins["data"])
        tag, ev = raw[:8], bytearray(raw[8:])
        if how == "short":
            ev = ev[:100]
        elif how == "side":
            ev[56] = 7
        elif how == "vsol":
            ev[97:105] = b"\0" * 8
        elif how == "long":
            ev[56] = 2
            ev += (bytes(range(256)) * 2)[:271]
        elif how == "unresolved":
            ins["programIdIndex"] = 99
        ins["data"] = w.b58encode(tag + bytes(ev))
        return bytes(ev)

    def test_the_blobs_of_a_hole_are_dumped_with_their_check(self):
        """The probe's Gc8bCfM7EqgMQajB "does not parse (2)" said nothing more: now each blob of a hole is in the log
        (probe and full runs): the signature in full, the slot, its length against EVENT_LEN, the check that failed,
        its first 300 bytes in hex; 20 a run at most."""
        led = Ledger()
        mint, curve = led.coin(134, T0, [(2.0 + i, key("d%d" % i), True, 10 ** 7) for i in range(26)])
        sigs = [e["signature"] for e in led.sigs[curve]]
        blobs = {}
        for i, how in [(1, "short"), (2, "vsol"), (3, "long"), (4, "unresolved")] + [(i, "side") for i in range(5, 26)]:
            blobs[sigs[i]] = self.spoil(led, sigs[i], how)
        said, seen = [], collections.Counter()
        lines, s = w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, note=said.append, seen=seen)
        self.assertEqual((s["tx_kinds"]["undecodable"], s["covered_to"]), (25, led.sigs[curve][1]["blockTime"]))
        dumps = [x for x in said if x.startswith("wallets · DUMP ")]
        self.assertEqual((len(dumps), seen["dumps"], seen["dumps_left_out"]), (20, 20, 5))
        for k, x in enumerate(dumps):
            self.assertTrue(x.startswith("wallets · DUMP %d/20 · " % (k + 1)), x[:40])
            self.assertIn("signature %s · slot %d" % (sigs[k + 1], led.sigs[curve][k + 1]["slot"]), x)
            self.assertIn("of mint %s" % mint, x)
        self.assertIn("event_cpi blob 1 of 1 of mint", dumps[0])
        self.assertIn("· 100 bytes (EVENT_LEN 129) · check: too short: 100 bytes, EVENT_LEN 129 · hex %s" % (
            blobs[sigs[1]].hex()), dumps[0])
        self.assertTrue(dumps[0].endswith(blobs[sigs[1]].hex()))
        self.assertIn("check: virtual SOL reserves 0 (offsets 97 / 105)", dumps[1])
        self.assertIn("· 400 bytes (EVENT_LEN 129) · check: is_buy byte 0x02 at offset 56 (not 0 or 1) · hex %s ... "
                      "(+100 bytes)" % blobs[sigs[3]][:300].hex(), dumps[2])
        self.assertIn("unresolved blob 1 of 1", dumps[3])
        self.assertIn("check: parses, but its program index is past the keys", dumps[3])
        self.assertIn("check: is_buy byte 0x07", dumps[4])
        # a second coin in the same run: the run's bound is spent
        led.calls = []
        w.fetch_coin(self.rpc(led), coin_dict(mint, curve, T0), window_s=600, note=said.append, seen=seen)
        self.assertEqual(len([x for x in said if x.startswith("wallets · DUMP ")]), 20)
        # a full run (not a probe) dumps them too
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, [(mint, curve, T0)])
        said = []
        rep = w.fetch(tapes, os.path.join(self.dir, "full"), window_s=600, rpc=self.rpc(led), tag="f",
                      now=T0 + 10 ** 5, say=said.append)
        self.assertEqual(len([x for x in said if x.startswith("wallets · DUMP ")]), 20)
        # the review's rpc/R4-2: the blobs past the bound were counted and never read: the report and the run's
        # summary line say how many (one bad coin or a decoder break: whether DECODER_REV must move)
        self.assertEqual(rep["dumps"], {"shown": 20, "left_out": 5, "max": 20})
        self.assertIn("20 hole blobs dumped, 5 more left out (DUMPS 20 a run)", w.summary_text(rep))
        self.assertIn("20 hole blobs dumped, 5 more left out (DUMPS 20 a run)", said[-1])
        self.assertIn("5 more left out", w.fetch_markdown(rep))

    def test_a_full_runs_log_gives_the_explain_input_of_a_hole_no_dump_shows(self):
        """The review's rpc/R4-1: the workflow says the explain input comes from the log's "first hole" and DUMP lines,
        but a full run's coin line printed only the hole signature's first 16 characters and the mint's first 8 (no
        curve, no slot), and parse_spec needs the whole signature, or the curve and the slot: a missing hole, or an
        undecodable one with no blob ("no meta"), could not be explained from the log. Now the coin line carries the
        signature in full, its slot and the curve, and both specs built from it parse."""
        for how in ("missing", "no meta"):
            led = Ledger()
            mint, curve = led.coin(160, T0, [(0.5 * i, key("x%d" % i), True, 10 ** 8) for i in range(30)])
            sigs = [e["signature"] for e in led.sigs[curve]]
            if how == "missing":
                led.null[sigs[11]] = "always"
            else:
                led.txs[sigs[11]]["meta"] = None
            tapes = os.path.join(self.dir, "tapes-" + how.replace(" ", "_"))
            self.write_tapes(tapes, [(mint, curve, T0)])
            said = []
            w.fetch(tapes, os.path.join(self.dir, "out-" + how.replace(" ", "_")), window_s=600, rpc=self.rpc(led),
                    tag="r", now=T0 + 10 ** 5, say=said.append)
            self.assertFalse(any(x.startswith("wallets · DUMP ") for x in said))      # no blob: no DUMP line
            slot = led.sigs[curve][11]["slot"]
            line = next(x for x in said if x.startswith("wallets · 1/1 coins:"))
            kind = "missing" if how == "missing" else "undecodable"
            self.assertIn("first hole: %s at place 11 of 31, signature %s, slot %d, curve %s" % (kind, sigs[11], slot,
                                                                                               curve), line)
            self.assertEqual(w.parse_spec("sig=%s" % sigs[11]), {"sig": sigs[11]})
            self.assertEqual(w.parse_spec("curve=%s slot=%d prefix=%s" % (curve, slot, sigs[11][:16])),
                             {"curve": curve, "slot": slot, "prefix": sigs[11][:16]})

    def test_the_report_counts_the_coins_done_for_the_chain(self):
        """wallets.json says how many coins are done in all the runs' trades and how many watched ones are not yet:
        the workflow's chain stops at max_coins (chain_next)."""
        led = Ledger()
        coins = []
        for i in range(4):
            mint, curve = led.coin(140 + i, T0 + 1000 * i, [(3.0 + j, key("cc%d" % j), True, 10 ** 7)
                                                            for j in range(3)])
            coins.append((mint, curve, T0 + 1000 * i))
        tapes = os.path.join(self.dir, "tapes")
        self.write_tapes(tapes, coins)
        out = os.path.join(self.dir, "t")
        quiet = lambda x: None
        r1 = w.fetch(tapes, out, window_s=600, max_coins=3, rpc=self.rpc(led), tag="a", now=T0 + 10 ** 5, say=quiet)
        self.assertEqual((r1["done_total"], r1["left"], r1["target"], r1["fetched"]), (3, 1, 3, 3))
        self.assertIn("3 coins done in the runs' trades that the study can still use (created since %s: the tapes' "
                      "336 h less 6 h for each of the chain's 0 runs still to go; the chain's target 3; 3 done in all "
                      "the runs' trades), 1 watched coins not yet" % w.iso(T0 + 10 ** 5 - 336 * 3600.0),
                      w.summary_text(r1))
        self.assertEqual(w.chain_next(r1, 4)[0], 0)                     # the target is reached
        r2 = w.fetch(tapes, out, window_s=600, max_coins=10, rpc=self.rpc(led), tag="b", now=T0 + 10 ** 5, say=quiet)
        self.assertEqual((r2["done_before"], r2["done_total"], r2["left"], r2["fetched"]), (3, 4, 0, 1))
        r3 = w.fetch(tapes, out, window_s=600, max_coins=10, rpc=self.rpc(led), tag="c", now=T0 + 10 ** 5, say=quiet)
        self.assertEqual((r3["stopped"], r3["done_total"], r3["left"]), ("nothing to fetch", 4, 0))
        self.assertEqual(w.chain_next(r3, 4), (0, "no watched coin left to fetch"))
        rp = w.fetch(tapes, os.path.join(self.dir, "p"), window_s=600, probe=2, rpc=self.rpc(led), tag="p",
                     now=T0 + 10 ** 5, say=quiet)
        self.assertEqual((rp["done_total"], rp["left"]), (0, 4))         # a probe's coins are never done

    def test_the_chains_target_counts_only_the_coins_the_study_can_still_use(self):
        """The review's ops/R5-1: done_total counted every done coin of the pulled trades (kept 30 days), while the
        final study leaves out every coin created before its downloaded tapes start (14 days at most): a chain
        dispatched again 20 days after an earlier one stopped after its first run as "target reached", the study
        judging only that run's coins. Five coins done 20 days ago, then a run of a 5-run chain on new tapes whose
        budget leaves watched coins unfetched: the old five count for nothing, the chain goes on, and done_total is
        what copystudy.load keeps on the new tapes."""
        cs = load("memebot", "copystudy")
        led = Ledger()
        old_t = T0 - 20 * 86400

        def tapes_at(folder, coins, base):
            os.makedirs(folder, exist_ok=True)
            lines = [{"k": "start", "t": base - 100, "v": 2, "cfg": {}}, {"k": "sol", "t": base - 99, "usd": 150.0}]
            for i, (mint, curve, t0) in enumerate(coins):
                lines.append({"k": "create", "t": t0, "m": mint, "symbol": "C%d" % i, "name": "Coin %d" % i,
                              "creator": key("dev-of-%s" % mint), "initialBuy": 0, "solAmount": 0,
                              "bondingCurveKey": curve, "vSolInBondingCurve": 30.0, "vTokensInBondingCurve": 1.073e9,
                              "marketCapSol": 27.96, "is_mayhem_mode": False, "pool": "pump", "_rx": t0})
                for k in range(1, 6):
                    lines.append({"k": "c", "t": t0 + k, "m": mint, "s": 1000 + k, "vs": int(30.1e9),
                                  "vt": int(30 * 1.073e9 / 30.1 * 1e6), "rs": int(0.1e9)})
            with open(os.path.join(folder, time.strftime("%Y-%m-%dT%H.jsonl", time.gmtime(base))), "w") as fh:
                for x in sorted(lines, key=lambda x: x["t"]):
                    fh.write(json.dumps(x) + "\n")
            return os.path.dirname(folder)

        def coins(n, base, salt):
            got = []
            for i in range(n):
                m, c = led.coin(salt + i, base + 1000 * i, [(3.0 + j, key("%d-%d" % (salt, j)), True, 10 ** 7)
                                                           for j in range(3)])
                got.append((m, c, base + 1000 * i))
            return got

        out = os.path.join(self.dir, "trades")
        quiet = lambda x: None
        t_old = tapes_at(os.path.join(self.dir, "tapes_old", "1-1"), coins(5, old_t, 500), old_t)
        t_new = tapes_at(os.path.join(self.dir, "tapes_new", "2-1"), coins(10, T0, 600), T0)
        r1 = w.fetch(t_old, out, window_s=600, max_coins=5, rpc=self.rpc(led), tag="111", now=old_t + 10 ** 5,
                     say=quiet)
        self.assertEqual((r1["fetched"], r1["done_total"]), (5, 5))
        r2 = w.fetch(t_new, out, window_s=600, max_coins=8, rpc=self.rpc(led, max_calls=16), tag="222",
                     now=T0 + 10 ** 5, say=quiet, runs=5)
        self.assertGreater(r2["left"], 0)                                 # watched coins the budget left unfetched
        self.assertEqual(r2["done_all"], 5 + r2["done_total"])           # the old five are done, never counted
        self.assertEqual(r2["settings"]["keep_from"], w.iso(T0 + 10 ** 5 - (336 - 4 * 6) * 3600.0))
        n, why = w.chain_next(r2, "5")
        self.assertEqual(n, 4, why)                                       # the chain goes on
        _, counts, _ = cs.load(out, t_new, max_tx=200)
        self.assertEqual(counts["usable"], r2["done_total"])
        self.assertEqual(counts["unusable"].get("created before the downloaded tapes"), 5)
        # the workflow passes the chain's runs to the fetch
        with open(os.path.join(ROOT, ".github", "workflows", "wallets.yml"), encoding="utf-8") as fh:
            self.assertIn('--runs "${RUNS:-1}"', fh.read())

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


class Explain(unittest.TestCase):
    """wallets.py explain: one transaction read again (one getTransaction) and shown byte by byte: the decoder's
    verdict, the skeleton, every pump.fun instruction and Program data blob in hex with its TradeEvent check, the
    log; or the curve's transactions in a slot, found by paging back only as far as that slot."""

    def setUp(self):
        env = unittest.mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)

    def probe_like(self, led, n=150):
        """A coin whose third transaction is the probe's hole: an event CPI of the mint with is_buy 2 beside a
        tagless pump.fun inner instruction, a log with its own Program data and instruction lines."""
        mint, curve = led.coin(n, T0, [(2.0 + i, key("x%d" % i), True, 10 ** 7) for i in range(4)])
        sig = led.sigs[curve][2]["signature"]
        t = led.txs[sig]
        ins = t["meta"]["innerInstructions"][0]["instructions"]
        raw = bytearray(w.b58decode(ins[0]["data"]))
        raw[8 + 56] = 2
        ins[0]["data"] = w.b58encode(bytes(raw))
        ins.append({"programIdIndex": 2, "accounts": [1], "data": w.b58encode(w.EVENT_CPI_TAG_LE), "stackHeight": 2})
        t["meta"]["logMessages"].insert(2, "Program data: " + base64.b64encode(b"\x01\x02\x03").decode())
        led.txs[sig] = v1(t)
        led.txs[sig]["transaction"]["message"]["accountKeys"][1] = curve
        return mint, curve, sig, bytes(raw)

    def test_explain_one_signature(self):
        led = Ledger()
        mint, curve, sig, raw = self.probe_like(led)
        said = []
        code = w.main(["explain", "--sig", sig, "--mint", mint], rpc=rpc_with(led, Clock()), say=said.append)
        self.assertEqual(code, 0)
        self.assertEqual([m for m, _ in led.calls], ["getTransaction"])            # one call
        self.assertEqual(led.calls[0][1][1], {"encoding": "json", "commitment": "confirmed",
                                              "maxSupportedTransactionVersion": 1})
        text = "\n".join(said)
        for part in ("explain · %s · slot " % sig, "· version 1 ·",
                     "the decoder, as a trade of mint %s: undecodable (a TradeEvent of the mint that does not parse "
                     "(1)) · 0 trades · its 1 blobs that do not parse are shown below" % mint,
                     "explain · skeleton · version 1",
                     "pump.fun inner heads e445a52e51cb9a1d+ x1, e445a52e51cb9a1d+bddb7fd34ee661ee x1",
                     "inner instruction 0.0 (stack 2) to pump.fun · 137 bytes · event-CPI tag (le) · head "
                     "bddb7fd34ee661ee · TradeEvent: DOES NOT PARSE: is_buy byte 0x02 at offset 56 (not 0 or 1)",
                     "fields as read: mint %s, sol " % mint, "is_buy_byte 2, user ",
                     "bytes_after 0 · hex " + raw.hex(),
                     "inner instruction 0.1 (stack 2) to pump.fun · 8 bytes · event-CPI tag (le) · head  · hex "
                     "e445a52e51cb9a1d", "Program data while pump.fun ran · 3 bytes · head 010203 · hex 010203",
                     "top-level instruction 0 to pump.fun", "explain · log: Program log: Instruction: Buy",
                     "postTokenBalances of the mint"):
            self.assertIn(part, text)
        # no --mint: every TradeEvent's mint is tried
        said = []
        self.assertEqual(w.main(["explain", "--sig", sig], rpc=rpc_with(led, Clock()), say=said.append), 0)
        self.assertTrue(any("the decoder, as a trade of mint %s: undecodable" % mint in x for x in said))
        # a signature the node does not have: said, exit 1
        led.txs.pop(sig)
        said = []
        self.assertEqual(w.main(["explain", "--sig", sig], rpc=rpc_with(led, Clock()), say=said.append), 1)
        self.assertIn("no transaction (null: the node does not have it)", said[-1])

    def test_explain_a_curve_slot_and_prefix(self):
        """--curve --slot --sig-prefix (the log's "first hole" line has them): the curve busy long after the slot
        (2500 later transactions) is paged from a block just after the slot (getBlock: one page, not three), never
        past it; without such a block (a node with no getBlock) from now, at most --max-pages pages."""
        led = JumpLedger()
        rows = [(2.0 + i, key("y%d" % i), True, 10 ** 7) for i in range(4)]
        mint, curve = led.clocked(151, T0, rows, after=2500)
        e = led.sigs[curve][2]
        sig, raw = e["signature"], None
        said = []
        code = w.main(["explain", "--spec", "curve=%s slot=%d prefix=%s" % (curve, e["slot"], sig[:16])],
                      rpc=rpc_with(led, Clock()), say=said.append)
        self.assertEqual(code, 0)
        kinds = collections.Counter(m for m, _ in led.calls)
        self.assertEqual((kinds["getBlock"], kinds["getSignaturesForAddress"], kinds["getTransaction"]), (1, 1, 1))
        self.assertEqual([p for m, p in led.calls if m == "getTransaction"][0][0], sig)
        self.assertIn("explain · 1 signatures of curve %s in slot %d starting %s (1 pages, from a block just after "
                      "the slot)" % (curve, e["slot"], sig[:16]), said)
        self.assertTrue(any(x.startswith("explain · %s · slot %d" % (sig, e["slot"])) for x in said))
        led2 = Ledger()
        mint2, curve2 = led2.coin(152, T0, rows, after=2500)
        e2 = led2.sigs[curve2][1]
        said = []
        code = w.main(["explain", "--curve", curve2, "--slot", str(e2["slot"]), "--max-pages", "2"],
                      rpc=rpc_with(led2, Clock()), say=said.append)
        self.assertEqual(code, 1)                                               # two pages do not reach it
        self.assertEqual(sum(1 for m, _ in led2.calls if m == "getSignaturesForAddress"), 2)
        led2.calls = []
        code = w.main(["explain", "--curve", curve2, "--slot", str(e2["slot"])], rpc=rpc_with(led2, Clock()),
                      say=said.append)
        self.assertEqual(code, 0)
        self.assertEqual(sum(1 for m, _ in led2.calls if m == "getSignaturesForAddress"), 3)
        self.assertEqual([p[0] for m, p in led2.calls if m == "getTransaction"], [e2["signature"]])

    def test_the_spec(self):
        c, s_ = key("c"), w.b58encode(hashlib.sha256(b"s").digest() * 2)
        self.assertEqual(w.parse_spec("curve=%s slot=474694448 prefix=Gc8bCfM7EqgMQajB" % c),
                         {"curve": c, "slot": 474694448, "prefix": "Gc8bCfM7EqgMQajB"})
        self.assertEqual(w.parse_spec(" sig=%s, mint=%s " % (s_, c)), {"sig": s_, "mint": c})
        for bad in ("", "slot=5", "curve=%s" % c, "sig=abc", "curve=%s slot=x1" % c, "curve=0OIl slot=1",
                    "curve=%s slot=1 who=me" % c, "sig=%s sig=%s" % (s_, s_), "sig=%s; rm -rf /" % s_,
                    "curve=%s slot=1 prefix=0" % c):
            with self.assertRaises(ValueError, msg=bad):
                w.parse_spec(bad)
        for argv in (["explain"], ["explain", "--sig", "abc"], ["explain", "--spec", "slot=1"],
                     ["explain", "--curve", c], ["explain", "--curve", c, "--slot", "x"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                w.main(argv, rpc=rpc_with(Ledger(), Clock()), say=lambda x: None)
            self.assertEqual(cm.exception.code, 2, argv)


class Chain(unittest.TestCase):
    """The workflow's chain (wallets.yml's last steps): the next run's runs from this run's report."""

    def test_chain_next(self):
        rep = {"settings": {"probe": 0, "max_coins": 1200}, "stopped": "time", "stopped_kind": "Budget",
               "done_total": 250, "left": 20000, "target": 1200}
        self.assertEqual(w.chain_next(rep, "5"), (4, "250 coins done of 1200, 20000 watched coins not yet"))
        self.assertEqual(w.chain_next(rep, "2")[0], 1)
        self.assertEqual(w.chain_next(rep, "1"), (0, "the last run of the chain (runs 1)"))
        self.assertEqual(w.chain_next(rep, "0")[0], 0)
        self.assertEqual(w.chain_next(rep, "50")[0], 11)                # 12 runs at most
        self.assertEqual(w.chain_next(rep, "x")[0], 0)
        self.assertEqual(w.chain_next(None, "3"), (2, "the report could not be read: chained anyway"))
        self.assertEqual(w.chain_next(dict(rep, settings={"probe": 25}), "3"), (0, "a probe never chains"))
        n, why = w.chain_next(dict(rep, stopped="HTTP 403 from the RPC node: it refuses this client",
                                   stopped_kind="Blocked"), "3")
        self.assertEqual(n, 0)
        self.assertIn("403", why)
        n, why = w.chain_next(dict(rep, stopped="12 answers in a row were 429", stopped_kind="Blocked"), "3")
        self.assertEqual(n, 0)
        self.assertEqual(w.chain_next(dict(rep, done_total=1200), "3")[0], 0)
        self.assertEqual(w.chain_next(dict(rep, stopped="nothing to fetch", left=0), "3")[0], 0)
        self.assertEqual(w.chain_next({"settings": {"max_coins": 1200}, "target": 1200, "done_total": 250, "left": 0,
                                       "stopped": None}, "3")[0], 0)   # no watched coin left, whatever stopped it
        self.assertEqual(w.chain_next({"settings": {}}, "3")[0], 2)    # an old report: chained anyway

    def test_the_command_line(self):
        d = tempfile.mkdtemp(prefix="wallets-chain-")
        self.addCleanup(shutil.rmtree, d, True)
        env = unittest.mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        rep, out = os.path.join(d, "wallets.json"), os.path.join(d, "out")
        with open(rep, "w") as fh:
            json.dump({"settings": {"probe": 0}, "done_total": 10, "left": 5, "target": 1200}, fh)
        said = []
        self.assertEqual(w.main(["chain", "--report", rep, "--runs", "3", "--github-output", out], say=said.append), 0)
        self.assertEqual(said, ["wallets · chain: 10 coins done of 1200, 5 watched coins not yet -> the next run with "
                                "runs 2"])
        self.assertEqual(w.main(["chain", "--report", os.path.join(d, "none.json"), "--runs", "1", "--github-output",
                                 out], say=said.append), 0)
        with open(out) as fh:
            self.assertEqual(fh.read(), "next=2\nnext=0\n")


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


class FakeLooks(object):
    """GitHub's API as wallets.pull calls it (get_json / pages / download), made up for the earlier looks: each
    artifact (name, look id) a copystudy.json of 42 combinations, each run on its branch (a workflow_dispatch of
    wallets.yml in o/r), the downloads in `bad` an HTTP 502, the listing an HTTP 502 (listing) or cut at its page
    bound (cut: pages' own warning)."""

    def __init__(self, arts, branches, bad=(), listing=False, cut=False):
        self.arts, self.branches, self.bad, self.listing, self.cut = list(arts), branches, set(bad), listing, cut

    def get_json(self, path):
        if path == "/repos/o/r":
            return {"default_branch": "main"}, {}
        if "/actions/workflows/" in path:
            return {"id": 77, "path": ".github/workflows/wallets.yml"}, {}
        rid = int(path.rsplit("/", 1)[1])
        return {"id": rid, "workflow_id": 77, "path": ".github/workflows/wallets.yml", "event": "workflow_dispatch",
                "head_repository": {"full_name": "o/r"}, "head_branch": self.branches[rid]}, {}

    def pages(self, path, key, warn=None):
        if self.listing:
            raise w.fetch_tapes.ApiError(502, path, "Bad Gateway")
        for name, _ in self.arts:
            yield {"id": name, "name": name, "expired": False, "created_at": "2026-11-26T10:00:00Z",
                   "archive_download_url": "dl/" + name}
        if self.cut and warn:
            warn("stopped after 100 pages of %s (10000 items): the rest is not read" % path)

    def download(self, url):
        name = url[len("dl/"):]
        if name in self.bad:
            raise w.fetch_tapes.ApiError(502, url, "Bad Gateway")
        return _zip({"copystudy.json": json.dumps({"look": {"id": dict(self.arts)[name], "combos": 42}})})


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

    def test_strict_pull_fails_when_any_look_is_not_read(self):
        """The review's ops/R5-2: the looks pull failed open (a listing that could not be read: exit 0 and "this run
        starts from none"; a download that failed: a plain "warning:" line and exit 0; a listing cut at its page
        bound: a warning), and the study then ran on the looks that came, a Bonferroni M too small (3 earlier looks
        lost: M 42 instead of 168, z 3.241 instead of 3.617: anti-conservative). --strict (the workflow's looks step,
        which the study steps need) exits 1 on each of the three, said as an error; a failed download is a ::warning::
        annotation under GitHub Actions; every look read: 0. Without --strict (the trades pull) it still fails open."""
        cs = load("memebot", "copystudy")
        arts, on_main = [("copystudy-11", "a"), ("copystudy-12", "b")], {11: "main", 12: "main"}
        d = tempfile.mkdtemp(prefix="wallets-strict-")
        try:
            def go(api, strict, tag):
                said, out, man = [], os.path.join(d, tag), os.path.join(d, tag + ".json")
                with unittest.mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
                    code = w.main(["pull", "--repo", "o/r", "--prefix", "copystudy", "--out", out, "--manifest", man]
                                  + (["--strict"] if strict else []), api=api, say=said.append)
                with open(man, encoding="utf-8") as fh:
                    return code, json.load(fh), said, sorted(cs.read_looks(out))

            for name, api, mark in (("listing", FakeLooks(arts, on_main, listing=True), "error"),
                                    ("download", FakeLooks(arts, on_main, bad={"copystudy-12"}), "failed"),
                                    ("cut", FakeLooks(arts, on_main, cut=True), "truncated")):
                code, man, said, _ = go(api, False, name + "-open")
                self.assertEqual(code, 0, name)
                self.assertTrue(man.get(mark), (name, man))
                code, man, said, got = go(api, True, name + "-strict")
                self.assertEqual(code, 1, name)
                self.assertTrue(man.get(mark), (name, man))
                self.assertTrue(said[-1].startswith("::error::not every copystudy artifact was read ("), said[-1])
                self.assertTrue(said[-1].endswith("): --strict"), said[-1])
                if name == "download":
                    self.assertEqual(got, ["a"])
                    self.assertIn("::warning::copystudy-12 not downloaded: ApiError: HTTP 502 from dl/copystudy-12: "
                                  "Bad Gateway", said)
                    self.assertEqual(man["failed"], ["copystudy-12: ApiError: HTTP 502 from dl/copystudy-12: "
                                                     "Bad Gateway"])
            code, man, said, got = go(FakeLooks(arts, on_main), True, "whole")
            self.assertEqual((code, got, man["failed"]), (0, ["a", "b"], []))
            self.assertNotIn("error", man)
            self.assertNotIn("truncated", man)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_look_on_another_branch_is_pulled_with_any_branch(self):
        """The review's ops/R5-3: a study on another branch (dispatched there: no chain, the copy study runs) is a look
        at the default branch's held-out coins all the same, and the looks pull took the default branch's runs only
        (fetch_tapes.not_the_bot): the default branch's next study never counted it. The workflow's looks pull passes
        --branch '*' (Workflow.test_every_earlier_look_or_no_study); here pull itself: without a branch the other
        branch's report is left out, with "*" it is read and counted."""
        cs = load("memebot", "copystudy")
        api = FakeLooks([("copystudy-11", "a"), ("copystudy-13", "c")], {11: "main", 13: "try-x"})
        d = tempfile.mkdtemp(prefix="wallets-branch-")
        try:
            man = w.pull(api, "o/r", os.path.join(d, "main"), say=lambda m: None, prefix="copystudy")
            self.assertEqual(man["skipped"], ["copystudy-13: a run on the branch try-x (the bot's is main)"])
            self.assertEqual(sorted(cs.read_looks(os.path.join(d, "main"))), ["a"])
            man = w.pull(api, "o/r", os.path.join(d, "any"), branch="*", say=lambda m: None, prefix="copystudy")
            self.assertEqual((man["skipped"], len(man["pulled"])), ([], 2))
            self.assertEqual(sorted(cs.read_looks(os.path.join(d, "any"))), ["a", "c"])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_each_attempts_report_is_its_own_look(self):
        """The review's ops/R5-4: the reports were one artifact a run (copystudy-<run id>, overwrite: true), so a
        re-run attempt that studied again (its held-out coins and look id differ: it fetched more) replaced the look
        its first attempt had published, and every later study counted one look too few. The workflow uploads
        copystudy-<run id>-<attempt> (Workflow.test_every_earlier_look_or_no_study); pull reads each attempt into
        OUT/<run id>-<attempt>/ side by side and read_looks counts both; two attempts with the same id (the same coins
        judged the same way) are one look; an older copystudy-<run id> is still read."""
        cs = load("memebot", "copystudy")
        arts = [("copystudy-400", "W"), ("copystudy-500-1", "X"), ("copystudy-500-2", "Y"),
                ("copystudy-501-1", "Z"), ("copystudy-501-2", "Z")]
        api = FakeLooks(arts, {400: "main", 500: "main", 501: "main"})
        d = tempfile.mkdtemp(prefix="wallets-attempts-")
        try:
            out = os.path.join(d, "looks")
            man = w.pull(api, "o/r", out, say=lambda m: None, prefix="copystudy")
            self.assertEqual([p["name"] for p in man["pulled"]], [n for n, _ in arts])
            self.assertEqual(sorted(os.listdir(out)), ["400", "500-1", "500-2", "501-1", "501-2"])
            looks = cs.read_looks(out)
            self.assertEqual(sorted(looks), ["W", "X", "Y", "Z"])
            self.assertEqual(sum(lk["combos"] for lk in looks.values()), 4 * 42)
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
            # --max-tx: 200 by default, the flag's when given (the review's tests F7)
            led3 = Ledger()
            mint3, curve3 = led3.coin(51, T0, [(2.0 + 0.5 * i, key("cl%d" % i), True, 10 ** 7) for i in range(300)])
            write_tapes(os.path.join(d, "tapes3"), [(mint3, curve3, T0)])
            for extra, why in (([], "cap: 200 transactions"), (["--max-tx", "7"], "cap: 7 transactions")):
                tag = "cap%d" % len(extra)
                code = w.main(["fetch", "--tapes", os.path.join(d, "tapes3"), "--out", os.path.join(d, "t3"),
                               "--tag", tag] + extra, rpc=rpc_with(led3, Clock()), now=T0 + 10 ** 5,
                              say=lambda s: None)
                self.assertEqual(code, 0)
                with open(os.path.join(d, "t3", tag, "trades.jsonl")) as fh:
                    summ = [json.loads(x) for x in fh][-1]
                self.assertEqual((summ["k"], summ["why"], summ["max_tx"]), ("coin", why, int(why.split()[1])))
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
                          "max_minutes": "300", "max_tx": "200", "runs": "1", "explain": ""})
        self.assertEqual(doc["permissions"], {"actions": "read", "contents": "read"})     # the review's workflow W6
        self.assertEqual(doc["concurrency"], {"group": "wallets", "cancel-in-progress": False})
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
        names = [str(s.get("name", "")) for s in job["steps"]]
        step = lambda word: job["steps"][next(i for i, n in enumerate(names) if word in n)]
        at = lambda word: next(i for i, n in enumerate(names) if word in n)
        fetch, ex, chain = step("The wallets"), step("Explain"), step("The chain (")
        study, stapes, go = step("The copy study ("), step("The study's tapes"), step("The chain's go")
        self.assertEqual(fetch["id"], "fetch")
        self.assertIn('--max-tx "${MAX_TX:-200}"', fetch["run"])
        self.assertEqual(fetch["env"]["MAX_TX"], "${{ inputs.max_tx }}")
        # explain: its own step before the fetch, only when set, never stopping the run
        self.assertLess(at("Explain"), at("The wallets"))
        self.assertEqual(ex["if"], "${{ inputs.explain != '' }}")
        self.assertIn('memebot/wallets.py explain --spec "$EXPLAIN"', ex["run"])
        self.assertIn("|| echo", ex["run"])
        # the chain: decided right after the fetch, from wallets.json alone, before the study (the review's stats F3,
        # wallets W5, workflow W1, tests F4: the study runs on the chain's last run only, every intermediate study
        # would be one more look); only after a fetch that succeeded, never cancelled, never a probe, on the default
        # branch only (workflow W3: pull takes only its trades and looks)
        self.assertEqual(at("The chain ("), at("The wallets") + 1)
        self.assertLess(at("The chain ("), at("The copy study ("))
        for part in ("!cancelled()", "steps.fetch.outcome == 'success'", "inputs.probe == '0'",
                     "github.ref_name == github.event.repository.default_branch"):
            self.assertIn(part, chain["if"])
        self.assertIn("python3 memebot/wallets.py chain --report wallets.json --runs", chain["run"])
        self.assertIn('--github-output "$GITHUB_OUTPUT"', chain["run"])
        for st_ in (study, stapes):
            for part in ("!cancelled()", "inputs.probe == '0'", "steps.chain.outputs.next == ''",
                         "steps.chain.outputs.next == '0'"):
                self.assertIn(part, st_["if"])
        # the summary page's "the study waits" comes from the chain's go, once the uploads are known (the audit: a
        # step before them wrote it for a chain that then stopped); a note when runs > 1 off the default branch
        self.assertFalse(any("The copy study waits" in n for n in names))
        note = step("No chain off the default branch")
        for part in ("inputs.runs != '1'", "github.ref_name != github.event.repository.default_branch"):
            self.assertIn(part, note["if"])
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', note["run"])
        # the study's N is the fetch's (stats F4 / workflow W7); its tapes reach back to the oldest pulled coin
        # (stats F1 / wallets W4 / workflow W2 / tests F1), tapes/ stays the fetch's pool
        self.assertIn('--max-tx "${MAX_TX:-200}"', study["run"])
        self.assertEqual(study["env"], {"TAPES": "${{ steps.stapes.outputs.dir }}", "MAX_TX": "${{ inputs.max_tx }}"})
        self.assertIn('--tapes "${TAPES:-tapes}"', study["run"])
        self.assertLess(at("The study's tapes"), at("The copy study ("))
        self.assertEqual(w.TAPES_KEEP_H, 336)                            # memebot.yml's 14 days of tapes
        for part in ("wallets.read_trades(\"trades\"", "min(t0)", "wallets.TAPES_KEEP_H", "--out tapes_study",
                     "--hours \"$H\"", 'echo "dir=tapes_study" >> "$GITHUB_OUTPUT"', 'not x.get("probe")',
                     "wallets.fits_cap(x, n)",
                     '"${MAX_TX:-200}" <<\'EOF\''):
            self.assertIn(part, stapes["run"], part)
        self.assertEqual(stapes["env"]["MAX_TX"], "${{ inputs.max_tx }}")
        # the uploads have ids; the chain's go is the wallets job's last step and needs both (workflow W5)
        self.assertEqual((step("This run's trades")["id"], step("The reports")["id"]), ("trades_up", "reports_up"))
        self.assertEqual(at("The chain's go"), len(names) - 1)
        self.assertEqual(go["env"], {"NEXT": "${{ steps.chain.outputs.next }}",
                                     "TRADES_UP": "${{ steps.trades_up.outcome }}",
                                     "REPORTS_UP": "${{ steps.reports_up.outcome }}"})
        self.assertIn('[ "$TRADES_UP" = success ] && [ "$REPORTS_UP" = success ]', go["run"])
        self.assertIn('echo "next=$NEXT" >> "$GITHUB_OUTPUT"', go["run"])
        self.assertEqual(job["outputs"], {"next": "${{ steps.go.outputs.next }}"})
        self.assertIn("fetched_study.json", step("The reports")["with"]["path"])
        self.assertFalse(any("gh workflow run" in str(s_.get("run", "")) for s_ in job["steps"]))
        # the dispatch: its own job, the only token that may write (workflow W6), after the wallets job, never twice
        # for one run (workflow W4: a re-run attempt reads its earlier attempts' steps first)
        cj = doc["jobs"]["chain"]
        self.assertEqual((cj["needs"], cj["permissions"], cj["runs-on"]), ("wallets", {"actions": "write"},
                                                                          "ubuntu-latest"))
        self.assertLessEqual(cj["timeout-minutes"], 10)
        for part in ("!cancelled()", "needs.wallets.outputs.next != ''", "needs.wallets.outputs.next != '0'"):
            self.assertIn(part, cj["if"])
        chk, nxt = cj["steps"]                    # the audit of W4: the check its own step, the dispatch gated on it
        self.assertTrue(nxt["name"].startswith("The next run of the chain"))
        self.assertFalse(chk["name"].startswith("The next run of the chain"))  # its success is never a dispatch
        self.assertEqual((chk["id"], nxt["if"]), ("before", "${{ steps.before.outputs.go == '1' }}"))
        self.assertNotIn("exit 0", nxt["run"])     # the dispatch step concludes "success" only by dispatching
        self.assertEqual(nxt["env"]["GH_TOKEN"], "${{ github.token }}")
        self.assertEqual(nxt["env"]["GH_REPO"], "${{ github.repository }}")
        self.assertEqual(nxt["env"]["NEXT"], "${{ needs.wallets.outputs.next }}")
        self.assertIn('gh workflow run wallets.yml --ref "$GITHUB_REF_NAME"', nxt["run"])
        self.assertIn('ARGS=(-f runs="$NEXT")', nxt["run"])
        for part in ("GITHUB_RUN_ATTEMPT", 'actions/runs/$GITHUB_RUN_ID/attempts/$a/jobs',
                     'startswith("The next run of the chain")', '.conclusion == "success"', 'echo "go=1"'):
            self.assertIn(part, chk["run"])
        self.assertNotIn("gh workflow run", chk["run"])
        for name in on["workflow_dispatch"]["inputs"]:                      # every input passed on, runs - 1
            if name != "runs":
                self.assertIn('"%s=$%s"' % (name, name.upper()), nxt["run"], name)
                self.assertEqual(nxt["env"][name.upper()], "${{ inputs.%s }}" % name)
        self.assertNotIn("memebot.yml", nxt["run"])                         # never the bot's workflow
    def steps(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        if not shutil.which("bash"):
            self.skipTest("no bash")
        doc = yaml.safe_load(self.text)
        return doc["jobs"]["wallets"]["steps"], doc["jobs"]["chain"]["steps"]

    def bash(self, script, env):
        """A step's run as GitHub runs it (bash --noprofile --norc -eo pipefail) -> its exit code."""
        import subprocess
        return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script], env=env,
                              capture_output=True, text=True).returncode

    def test_a_skipped_dispatch_is_never_read_as_one_by_a_later_attempt(self):
        """The audit of the workflow W4 fix: the check's "no dispatch" ends ("could not be read", "already
        dispatched") were an exit 0 of the dispatch step itself, so it concluded "success" and a later attempt read
        that as a dispatch. Attempt 1's gh workflow run fails (nothing dispatched); attempt 2 cannot read attempt 1
        (an API error: no dispatch, never a second chain); attempt 3 dispatched nothing either ("attempt 2 ...
        already dispatched: none again", false). Now the check is its own step and the dispatch step concludes
        "success" only by dispatching: attempt 3 dispatches, attempt 4 never again. gh is a fake reading the
        attempts' jobs through the real jq."""
        _, (chk, nxt) = self.steps()
        if not shutil.which("jq"):
            self.skipTest("no jq")
        d = tempfile.mkdtemp(prefix="wallets-rerun-")
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "bin"))
        gh = os.path.join(d, "bin", "gh")
        with open(gh, "w") as fh:
            fh.write('#!/bin/bash\n'
                     'if [ "$1" = api ]; then\n'
                     '  a=$(echo "$2" | sed -n "s#.*/attempts/\\([0-9]*\\)/jobs#\\1#p")\n'
                     '  f="$FAKE/attempt$a.json"\n'
                     '  [ -f "$f" ] && [ ! -f "$FAKE/unreadable$a" ] || { echo "HTTP 502" >&2; exit 1; }\n'
                     '  [ "$3" = --jq ] && jq -r "$4" "$f"; exit 0\n'
                     'fi\n'
                     'if [ "$1" = workflow ] && [ "$2" = run ]; then\n'
                     '  [ -z "$FAIL_RUN" ] || { echo "HTTP 500" >&2; exit 1; }\n'
                     '  echo "$*" >> "$FAKE/dispatched"; exit 0\n'
                     'fi\n'
                     'exit 3\n')
        os.chmod(gh, 0o755)

        def attempt(n, fail_run=False, unreadable=()):
            for a in range(1, n):
                flag = os.path.join(d, "unreadable%d" % a)
                if a in unreadable:
                    open(flag, "w").close()
                elif os.path.exists(flag):
                    os.remove(flag)
            out = os.path.join(d, "out%d" % n)
            open(out, "w").close()
            env = dict(os.environ, PATH=os.path.join(d, "bin") + os.pathsep + os.environ.get("PATH", ""), FAKE=d,
                       GITHUB_RUN_ATTEMPT=str(n), GITHUB_RUN_ID="99", GITHUB_REPOSITORY="o/r", GITHUB_REF_NAME="main",
                       GITHUB_OUTPUT=out, NEXT="3", HOURS="96", MAX_COINS="1200", WINDOW_S="", SEED="7", PROBE="0",
                       MAX_MINUTES="300", MAX_TX="200", EXPLAIN="", FAIL_RUN="1" if fail_run else "")
            c1 = self.bash(chk["run"], env)
            with open(out) as fh:
                go = "go=1" in fh.read().split()
            concl = "skipped"
            if c1 == 0 and go:                                    # the dispatch step's if: steps.before.outputs.go
                concl = "success" if self.bash(nxt["run"], env) == 0 else "failure"
            with open(os.path.join(d, "attempt%d.json" % n), "w") as fh:
                json.dump({"jobs": [{"name": "wallets", "steps": [{"name": "The wallets", "conclusion": "success"}]},
                                    {"name": "chain", "steps": [
                                        {"name": chk["name"], "conclusion": "success" if c1 == 0 else "failure"},
                                        {"name": nxt["name"], "conclusion": concl}]}]}, fh)
            return concl

        def dispatched():
            if not os.path.exists(os.path.join(d, "dispatched")):
                return 0
            with open(os.path.join(d, "dispatched")) as fh:
                return fh.read().count("workflow run")
        self.assertEqual((attempt(1, fail_run=True), dispatched()), ("failure", 0))
        self.assertEqual((attempt(2, unreadable=(1,)), dispatched()), ("skipped", 0))
        self.assertEqual((attempt(3), dispatched()), ("success", 1))       # was: none, attempt 2 taken for one
        self.assertEqual((attempt(4), dispatched()), ("skipped", 1))       # never a second chain
        with open(os.path.join(d, "dispatched")) as fh:
            self.assertIn("-f runs=3", fh.read())

    def test_the_summary_says_the_study_waits_only_when_the_chain_goes(self):
        """The audit: "The copy study waits for the chain's last run" was written to the summary page before the go
        step checked the uploads; after a failed upload the page said the study waits while the chain had stopped.
        Now the go step writes it, only when it gives the chain its next, and says the stop otherwise."""
        steps, _ = self.steps()
        go = next(s_ for s_ in steps if str(s_.get("name", "")).startswith("The chain's go"))
        self.assertEqual(self.body.count("the copy study waits for the chain's last run"), 1)
        d = tempfile.mkdtemp(prefix="wallets-go-")
        self.addCleanup(shutil.rmtree, d, True)
        for trades_up, reports_up in (("success", "success"), ("failure", "success"), ("success", "failure")):
            out, page = os.path.join(d, "out"), os.path.join(d, "page")
            for p in (out, page):
                open(p, "w").close()
            env = dict(os.environ, GITHUB_OUTPUT=out, GITHUB_STEP_SUMMARY=page, NEXT="4", TRADES_UP=trades_up,
                       REPORTS_UP=reports_up)
            self.assertEqual(self.bash(go["run"], env), 0)
            with open(out) as fh:
                got = fh.read()
            with open(page) as fh:
                text = fh.read()
            ok = trades_up == reports_up == "success"
            self.assertEqual("next=4" in got, ok)
            self.assertEqual("the copy study waits for the chain's last run (4 more)" in text, ok)
            self.assertEqual("the chain stops here" in text, not ok)

    def test_the_study_tapes_reach_back_to_the_oldest_coin_the_study_uses(self):
        """The audit of the stats F1 / workflow W2 fix: the study's tapes step downloads back to the oldest pulled
        coin (its --hours: that coin's age + 1 h, never below `hours`, at most 336, the tapes' 14 days). A coin read
        only under another cap (an earlier run's 5000) is left out of the study (copystudy.best_summary), so it must
        not widen that download (up to 336 h and --max-mb 6000) for coins nobody judges; a probe's never counts.
        The step's own Python, run here."""
        steps, _ = self.steps()
        stapes = next(s_ for s_ in steps if str(s_.get("name", "")).startswith("The study's tapes"))
        script = stapes["run"].split("<<'EOF'\n", 1)[1].split("\nEOF\n", 1)[0]
        import subprocess
        import sys
        import time
        d = tempfile.mkdtemp(prefix="wallets-stapes-")
        self.addCleanup(shutil.rmtree, d, True)
        os.symlink(os.path.join(ROOT, "memebot"), os.path.join(d, "memebot"))
        now = time.time()

        def coin(mint, age_h, **kw):
            s_ = {"k": "coin", "mint": mint, "t0": now - age_h * 3600.0, "window_s": 600.0, "lo": 0, "hi": 0}
            s_.update(kw)
            return s_

        def hours(n, coins):
            os.makedirs(os.path.join(d, "trades", "r"), exist_ok=True)
            with open(os.path.join(d, "trades", "r", "trades.jsonl"), "w") as fh:
                for c in coins:
                    fh.write(json.dumps(c) + "\n")
            r = subprocess.run([sys.executable, "-", "96", str(n)], input=script, cwd=d, capture_output=True,
                               text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.split()
        coins = [coin("a", 50.0, complete=False, why="cap: 200 transactions", max_tx=200, txs=200),
                 coin("b", 199.5, complete=True, max_tx=5000, txs=1341),            # read only under 5000
                 coin("p", 300.0, complete=True, max_tx=200, txs=12, probe=True)]   # a probe's: never
        self.assertEqual(hours(200, coins), ["96", "0"])                 # was 201: b widened it for nothing
        self.assertEqual(hours(5000, coins), ["201", "1"])               # under 5000 b is the oldest the study uses
        self.assertEqual(hours(200, coins + [coin("e", 400.5, complete=True, max_tx=200, txs=40)]), ["336", "1"])
        self.assertEqual(hours(200, []), ["96", "0"])

    def step_text(self, title):
        """One step of the wallets job as written (its comment lines left out), from its "- name: <title>" on."""
        i = self.body.index("      - name: " + title)
        j = self.body.find("\n      - name: ", i + 1)
        return self.body[i:j if j > 0 else len(self.body)]

    def test_every_earlier_look_or_no_study(self):
        """The review's ops/R5-2: the looks step had no id and the study never asked how it went, while pull failed
        open (a listing or a download not read: exit 0): the study ran on fewer earlier looks than there were, a
        Bonferroni M too small. Now the looks pull is --strict, the study's tapes and the study need its outcome
        'success' (a skipped one is not: an earlier step failed), and a step says on the summary page why no study
        ran; continue-on-error, so a failed pull never stops the fetch. ops/R5-3: a study on another branch is a look
        all the same: the looks pull reads every branch (--branch '*'), the trades pull the default branch's only.
        ops/R5-4: the reports are one artifact an attempt (copystudy-<run id>-<attempt>), never overwritten: a re-run
        attempt's upload replaced the look its first attempt had published."""
        looks = self.step_text("The earlier studies")
        for part in ("id: looks", "continue-on-error: true", "--prefix copystudy", "--out looks",
                     "--manifest pulled_looks.json", "--strict", "--branch '*'"):
            self.assertIn(part, looks)
        self.assertNotIn("--branch", self.step_text("The earlier runs' trades"))
        self.assertLess(self.body.index("id: looks"), self.body.index("memebot/wallets.py fetch"))
        for title in ("The study's tapes", "The copy study ("):
            self.assertIn("steps.looks.outcome == 'success'", self.step_text(title))
        no = self.step_text("No copy study without every earlier look")
        for part in ("!cancelled()", "steps.chain.outputs.next == ''", "steps.looks.outcome != 'success'",
                     "echo \"::warning::no copy study", '>> "$GITHUB_STEP_SUMMARY"'):
            self.assertIn(part, no)
        self.assertIn("pull takes only its trades", self.step_text("No chain off the default branch"))
        reports = self.step_text("The reports")
        self.assertIn("name: copystudy-${{ github.run_id }}-${{ github.run_attempt }}", reports)
        self.assertNotIn("overwrite: true", reports)
        self.assertIn("overwrite: true", self.step_text("This run's trades"))  # the trades: one name, both attempts

    def test_read_only_and_wired(self):
        for word in ("meme-data", "git push", "git commit", "contents: write", "group: memebot", "memebot/bot.py",
                     "cancel-in-progress: true", "gh workflow run memebot"):
            self.assertNotIn(word, self.body)
        # the chain's dispatch, of this workflow only
        self.assertEqual(self.body.count('gh workflow run wallets.yml --ref "$GITHUB_REF_NAME"'), 1)
        self.assertEqual(set(__import__("re").findall(r"gh workflow run [\w.-]+", self.body)),
                         {"gh workflow run wallets.yml"})
        for word in ("workflow_dispatch:", "contents: read", 'MEMEBOT_LIVE: "0"',
                     'PYTHONUNBUFFERED: "1"', 'PYTHONDONTWRITEBYTECODE: "1"',
                     "memebot/fetch_tapes.py fetch", "--workflow memebot.yml", "memebot/wallets.py pull",
                     "--workflow wallets.yml", "memebot/wallets.py fetch --tapes tapes --out trades",
                     '--tag "$GITHUB_RUN_ID"', 'memebot/copystudy.py --trades trades --tapes "${TAPES:-tapes}"',
                     '--md "$GITHUB_STEP_SUMMARY"', "name: trades-${{ github.run_id }}",
                     "path: trades/${{ github.run_id }}/", "retention-days: 30",
                     "--prefix copystudy", "--out looks", "--looks looks", "actions: write", "group: wallets",
                     "cancel-in-progress: false", '--max-tx "${MAX_TX:-200}"', "memebot/wallets.py chain",
                     "memebot/wallets.py explain"):
            self.assertIn(word, self.body)
        for word in ("THE CAP (max_tx 200)", "sum of min(x, 200)", "about 65 a coin", "1593", "3907 of 4859",
                     "on the chain's LAST run only", "210 combinations, z 3.675 instead of 3.241",
                     "a coin created before the downloaded tapes start is left out of BOTH parts",
                     "The cap is part of the data", "a run on the default branch",
                     "a re-run attempt of a run that already dispatched never dispatches again",
                     "copystudy.py continues its curve past covered_to on the bot's own tape",
                     "a 300-minute run reads about 250 coins", "1200 coins take about 5 chained runs",
                     "x-ratelimit-method-limit", "THE CHAIN"):
            self.assertIn(word, " ".join(self.text.replace("#", " ").split()))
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
