#!/usr/bin/env python3
"""Meme Bot WALLETS: who bought and sold the bot's new pump.fun coins in their first minutes, read from Solana's
public RPC, for the copy-trading study (memebot/copystudy.py). Research on paper: no wallet, no money, no order.

    python3 memebot/wallets.py fetch --tapes DIR --out DIR [--window-s 600] [--max-coins 1200] [--seed 7]
                                     [--max-minutes 300] [--max-calls 100000] [--probe K] [--tag NAME]
                                     [--rpc URL] [--encoding json|jsonParsed] [--md FILE]
    python3 memebot/wallets.py pull --out DIR [--repo OWNER/NAME] [--workflow wallets.yml] [--manifest FILE]
                                    [--prefix trades|copystudy]

WHY: the owner's TikTok showed a memecoin app's "Weekly Top Trades" leaderboard: wallets that made a lot on new coins.
The idea is to copy their buys. The bot's tapes (memebot/recorder.py) carry no wallet at all (PumpPortal's free
stream gives the creates; its trade streams need a key), so the trades come from the chain itself: every buy and sell
of a pump.fun coin goes through its bonding curve account, and the program says who traded, how much and the curve's
reserves after the trade (its TradeEvent). This module only collects those trades; memebot/copystudy.py judges
whether copying anyone beats the costs on held-out coins, after our latency.

THE SAMPLE: the coins are picked UNIFORMLY AT RANDOM (random.Random(--seed) over the watched coins sorted by mint),
never by outcome. A sample of the coins that ran (the ones a leaderboard shows, the ones a person remembers) would make
every early buyer of them look like a genius: on a coin that went 10x everyone who bought in its first minute made
money, skill or not, and the losers' coins would be missing. "Watched" is the study's universe (memebot/study.py's
BASE-A): a create line on the tapes that newpairs.coin_from_create lets through with the run's settings (not mayhem
mode, a symbol, a pump.fun curve) and no "dec" skip line (a full watch list). The pick reads the create lines only
(the mint, its curve, the time, the creator): nothing that happened after the create can steer it. Coins already
in --out (a summary line that is complete, or final: over the per-coin transaction cap; fetched with at least this
run's --window-s and --slack-s: is_done) are skipped, so a run resumes where an earlier one stopped, also across runs
when their artifacts are unpacked into --out (the workflow's pull step); a coin cut by the budget, the page cap, a
missing transaction or a history the node lacks is fetched again from scratch next time (the study dedupes its
trades). A coin whose window
is not over yet (created less than --window-s + 60 s ago) waits for a later run.

THE RPC (https://api.mainnet-beta.solana.com, public, GitHub Actions only; never from a developer's sandbox):
  getSignaturesForAddress(bonding curve, {limit 1000, before}) newest first, page by page, back past the coin's
  create (a blockTime older than the window, or the account's history ends: a page shorter than the limit, whose
  oldest signature that did not fail is the create itself: it must lie within CREATE_LATE_S of the tape's t0, else
  the node lacks the coin's start and the coin is an error, fetched again next run, never "complete"); a coin still
  busy an hour past its window is not paged back from now: getBlockTime / getBlock find a signature just after its
  window to page from (_jump; a coin is never dropped for what it did later); then getTransaction(sig, {encoding, maxSupportedTransactionVersion 0,
  commitment "confirmed"}) for each signature in [create - --slack-s, create + --window-s] that did not fail (the
  list's "err": failed ones are counted, never fetched), the oldest first.
  The public node's published limits are about 100 requests / 10 s per IP, 40 / 10 s per method, 40 concurrent
  connections and 40 new connections / 10 s. Kept well under: one request at a time on one kept-alive HTTPS
  connection, at most --per-ip (60) and --per-method (36) calls in any 10 s and --min-gap-s (0.1 s) between two;
  an HTTP 429 (or a JSON-RPC 429) waits its Retry-After (else 1, 2, 4 ... 60 s, with jitter) and lowers both limits
  by 30 % (once a 10 s window at most: a burst is one signal), and every 100 successes in a row raise them a step
  again (+2 / +1, never past the configured ones: RateLimiter's additive increase, multiplicative decrease);
  --max-429 (12) in a row stop the run (a node that keeps refusing is never hammered); 403 / 401 stop it at once (the node refuses this IP); 5xx, time-outs (--timeout-s 30) and transient
  JSON-RPC errors (node behind, block not yet available) are tried again (--tries 6). A total budget of calls
  (--max-calls) and of wall time (--max-minutes) ends the run cleanly between two calls: the coin in progress gets a
  summary that says "budget" and how far it got.

THE DECODER (decode_tx): pump.fun's program 6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P emits a TradeEvent for every
buy and sell: the 8-byte Anchor discriminator sha256("event:TradeEvent")[:8], then mint (32 bytes), sol_amount u64
(lamports into or out of the curve, pump.fun's fee not in it), token_amount u64 (base units, 6 decimals), is_buy u8,
user (32 bytes: the trader), timestamp i64, virtual_sol_reserves, virtual_token_reserves, real_sol_reserves,
real_token_reserves (u64 each: the curve AFTER the trade), and more fields in newer program versions (fees, the
creator, ...: never needed here, and never an exact length required). It comes two ways:
  event_log  a log line "Program data: <base64>" (Anchor emit!), taken only while the pump.fun program is the one
             running (the "Program <id> invoke [n]" / "success" / "failed" lines are followed as a stack: another
             program can print the same bytes, a fake event to bait copy-traders, and it is never believed);
  event_cpi  an inner instruction to the pump.fun program itself whose data (base58 in the json encodings) is the
             8-byte event-CPI tag, then the discriminator and the fields (Anchor emit_cpi!; only the program can sign
             that self-call with its event authority, so it cannot be faked). The tag is sha256("anchor:event")[:8]
             as Anchor's u64 0x1d9acb512ea545e4 in little-endian bytes (e4 45 a5 2e 51 cb 9a 1d, the hash's bytes
             reversed); both byte orders are accepted and counted apart (the summary's "cpi_tags").
  The event's mint must be the coin's (a transaction can trade several coins); a failed transaction (meta.err) has no
  trade; a transaction can hold several trades (bundles): each one is a line, in the order the program emitted them;
  the same event seen both ways is one trade (event_cpi). When no event of the mint decodes, the trade is derived from
  the balances, flagged "fallback": the signer's own change in the mint's token balances (pre / post, by owner) is
  the side and the tokens, the curve account's lamport change the SOL (else the signer's, less the fee), and the
  curve's token balance after it the reserves on a standard curve (that balance less the 206.9 M kept for the
  migration is the real tokens; virtual tokens = real + 279.9 M, constant product). memebot/copystudy.py never prices
  a copy on a fallback's reserves: a coin's curve is cut at its first fallback trade. A transaction with no event and no token change of the signer is "no_trade" (a create without a dev buy,
  a fee claim, the migration); one with an event-shaped blob of the mint that does not parse, or no meta at all, is
  "undecodable". Every path is counted, per trade and per transaction, and printed; the probe shows them one by one.

THE OUTPUT: OUT/<tag>/trades.jsonl (tag: --tag, else the UTC time), appended coin by coin, one JSON object a line:
  {"k":"trade","mint","sig","slot","t","wallet","buy","sol","tokens","vsol","vtok","rsol","path","ix","pos"[,"x":1]}
      t the transaction's blockTime (whole seconds), sol / tokens the trade's SOL and whole tokens, vsol / vtok / rsol
      the curve after it (SOL, whole tokens; null on a fallback without the curve's balance), path event_log |
      event_cpi | fallback, ix its place among the coin's trades in that transaction, pos the transaction's place in
      the window's signature list (oldest first), x 1 when the trade completed the curve (no real tokens left).
  {"k":"coin","mint","curve","t0","creator","symbol","sol_usd","window_s","lo","hi","sigs","txs","trades","buys",
   "sells","failed_tx","missing","pages","calls","paths","tx_kinds","complete","why","covered_to","create_slot",
   "create_t","first_slot","first_t","tag","fetched"}
      one per coin fetched: t0 the tape's create time (when the bot's feed received it), [lo, hi] the window asked,
      complete true when every transaction in it was read, else why ("budget: calls" / "budget: time", "cap: N
      transactions" (final: never fetched again), "pages", "missing N", "blocked", "error: ...": all but the cap are
      fetched again by a later run) and covered_to: every trade before that blockTime
      is in the file (the study cuts the coin's window there); create_slot / create_t the account's first
      transaction when the history start was reached.
--probe K: K coins only, every transaction shown on stdout (its path, the trader, the amounts, the reserves, whether
they chain with the trade before: the curve's real SOL before this trade + its SOL = after), a decoder report at the
end, and the first raw transactions of each kind in OUT/<tag>/probe_raw.jsonl: the first run checks the decoder on
the real chain before a big fetch. A probe's summaries say "probe": true: never done (the full run fetches those coins
again) and never in the study, so a decoder found wrong on the real chain leaves nothing behind.

pull: the earlier runs' artifacts trades-<run id> (or, --prefix copystudy, the earlier studies' reports: copystudy.py
--looks counts each as a look at held-out data) of --workflow (wallets.yml) into OUT/<run id>/ through GitHub's REST
API with the job's own token (memebot/fetch_tapes.py's Api: pages, redirects, the token to the API host only; only
the workflow's own workflow_dispatch / schedule runs on the default branch, never a pull request's): the trades
accumulate across runs (30 days). Read-only.

HONEST LIMITS: blockTime is whole seconds (the study spreads a second's slots 0.4 s apart); the public node may be
slow, refuse a cloud IP or lack old transactions (each counted); a wallet is an address, not a person (one trader can
run many, a bot can be shared); trades after the window are not fetched. Standard library only.
"""

import argparse
import base64
import binascii
import collections
import datetime
import gzip
import hashlib
import http.client
import importlib.util
import json
import math
import os
import random
import re
import shutil
import ssl
import struct
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# the study's own loaders, the engine's rules for "watched" and its config, the tapes' fetcher (pull reuses its Api)
study = _load("memebot_wallets_study", os.path.join(HERE, "study.py"))
bot, newpairs, recorder = study.bot, study.newpairs, study.recorder
fetch_tapes = _load("memebot_wallets_fetch_tapes", os.path.join(HERE, "fetch_tapes.py"))

PUBLIC_RPC = "https://api.mainnet-beta.solana.com"
PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
TRADE_DISC = hashlib.sha256(b"event:TradeEvent").digest()[:8]       # bd db 7f d3 4e e6 61 ee
EVENT_CPI_TAG = hashlib.sha256(b"anchor:event").digest()[:8]         # 1d 9a cb 51 2e a5 45 e4
# Anchor writes the tag as the little-endian bytes of the u64 0x1d9acb512ea545e4 (its EVENT_IX_TAG_LE): the hash's
# first 8 bytes reversed, e4 45 a5 2e 51 cb 9a 1d, which is what explorers show at the head of pump.fun's event CPIs.
# Both orders are accepted (the discriminator after it must match too) and counted apart ("cpi_tags": le / sha).
EVENT_CPI_TAG_LE = EVENT_CPI_TAG[::-1]
EVENT_CPI_TAGS = {EVENT_CPI_TAG_LE: "le", EVENT_CPI_TAG: "sha"}
EVENT_LEN = 8 + 32 + 8 + 8 + 1 + 32 + 8 + 8 * 4       # 129: the fields read; newer versions add more after them
LAMPORTS, TOKEN_UNITS = 1e9, 1e6
VTOK_OFFSET = newpairs.START_VTOK - newpairs.STD_RTOK0  # 279.9 M: virtual tokens = real tokens + this (standard curve)
# the curve's token account holds the whole supply at the launch: the 793.1 M real tokens on sale AND the 206.9 M kept
# for the migration's pool (never sold on the curve), so its balance is real_token_reserves + this until the migration
RESERVE_TOK = newpairs.SUPPLY - newpairs.STD_RTOK0      # 206.9 M
PATHS = ("event_log", "event_cpi", "fallback")
TX_KINDS = ("trade", "no_trade", "failed", "undecodable", "missing")
USER_AGENT = "memebot-research"                       # a generic client name, nothing about the user
PAGE_LIMIT = 1000                                     # getSignaturesForAddress's largest page
FINAL_WHY = ("cap",)                                  # over the transaction cap is done: a retry would stop there too
                                                      # ("pages" is not: a coin busy AFTER its window must not be
                                                      # dropped for good by what it did later; fetch_coin)
JUMP_AFTER_S = 3600.0                                 # a first page this far past the window: jump (fetch_coin)
JUMP_PAD_S = 30.0                                     # the jump lands this long after the window's end
SLOT_S = 0.4                                          # a slot is about 400 ms (the jump's estimate only)
CREATE_LATE_S = 30.0                                  # the history's first transaction this long after the tape's t0:
                                                      # not the create (the node lacks the start: fetch_coin)
TRANSIENT = {-32005, -32004, -32603, -32014, -32016, -32429, 429}   # node behind, block not yet there, busy: again

DEFAULTS = {
    "window_s": 600.0,          # trades in [create - slack_s, create + window_s] are fetched
    "slack_s": 120.0,           # the chain's create comes before the feed's receive time (the tape's t0)
    "max_coins": 1200,
    "seed": 7,
    "max_minutes": 300.0,       # wall clock for the whole fetch (the workflow's job has 355 minutes)
    "max_calls": 100000,        # RPC calls in all
    "per_ip": 60,               # calls in any window_s10 (the public node: about 100)
    "per_method": 36,           # calls of one method in any window_s10 (the public node: 40; 10 % under it)
    "window_s10": 10.0,
    "min_gap_s": 0.1,           # between two calls at least
    "timeout_s": 30.0,
    "tries": 6,                 # one call: network errors, 5xx, 429, transient JSON-RPC errors
    "backoff_s": 1.0,           # 1, 2, 4 ... after a failure (without Retry-After)
    "max_backoff_s": 60.0,
    "max_429": 12,              # this many 429 in a row stop the run
    "max_tx": 5000,             # transactions read per coin at most (a busier coin is cut there: "cap")
    "max_pages": 100,           # signature pages per coin at most (100 000 signatures)
    "encoding": "json",
}


class Budget(Exception):
    """The run's budget is spent (calls or wall time): stop cleanly between two calls."""


class Blocked(Exception):
    """The node refuses us (403 / 401, or 429 after 429): stop the run, never hammer."""


class RpcError(Exception):
    """One request failed for good (a JSON-RPC error that is not transient, a bad answer, out of tries)."""


# ---------------------------------------------------------------- small helpers (garbage in never raises)

def num(x):
    """A finite float, or None (None, bools, NaN, inf, text)."""
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) else None


def iso(t):
    if t is None or not math.isfinite(t):
        return None
    return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=float(t))).strftime("%Y-%m-%dT%H:%M:%SZ")


def rnd(x, nd):
    return None if x is None else round(x, nd)


B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
B58_INDEX = {c: i for i, c in enumerate(B58)}


def b58decode(s, most=8192):
    """Base58 (Bitcoin's alphabet, Solana's) -> bytes, or None for anything that is not base58 (or longer than
    `most` characters: no instruction is that long)."""
    if not isinstance(s, str) or len(s) > most:
        return None
    n = 0
    for c in s:
        i = B58_INDEX.get(c)
        if i is None:
            return None
        n = n * 58 + i
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\x00" * (len(s) - len(s.lstrip("1"))) + body


def b58encode(b):
    n = int.from_bytes(bytes(b), "big")
    out = []
    while n:
        n, r = divmod(n, 58)
        out.append(B58[r])
    return "1" * (len(b) - len(bytes(b).lstrip(b"\x00"))) + "".join(reversed(out))


def b64decode(s):
    if not isinstance(s, str) or len(s) > 65536:
        return None
    try:
        return base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        return None


# ---------------------------------------------------------------- the TradeEvent decoder

def parse_trade_event(data):
    """A TradeEvent's bytes (its discriminator first) -> the fields as the chain has them (lamports, base units), or
    None when it is not one: too short, another discriminator, is_buy not 0 / 1, no reserves. Bytes past the fields
    read (newer program versions) are ignored."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < EVENT_LEN or bytes(data[:8]) != TRADE_DISC:
        return None
    data = bytes(data)
    sol, tok = struct.unpack_from("<QQ", data, 40)
    side = data[56]
    if side not in (0, 1):
        return None
    ts, = struct.unpack_from("<q", data, 89)
    vsol, vtok, rsol, rtok = struct.unpack_from("<QQQQ", data, 97)
    if vsol <= 0 or vtok <= 0:
        return None
    return {"mint": b58encode(data[8:40]), "sol": sol, "tok": tok, "buy": side == 1, "user": b58encode(data[57:89]),
            "ts": ts, "vsol": vsol, "vtok": vtok, "rsol": rsol, "rtok": rtok, "core": data[:EVENT_LEN]}


def event_bytes(mint, sol, tok, buy, user, ts, vsol, vtok, rsol, rtok, extra=b""):
    """A TradeEvent's bytes from its fields (keys as base58 text): the tests' synthetic chain, and the layout written
    down once more in code."""
    return (TRADE_DISC + _key32(mint) + struct.pack("<QQ", int(sol), int(tok)) + bytes([1 if buy else 0])
            + _key32(user) + struct.pack("<q", int(ts))
            + struct.pack("<QQQQ", int(vsol), int(vtok), int(rsol), int(rtok)) + bytes(extra))


def _key32(k):
    b = b58decode(k) if isinstance(k, str) else bytes(k)
    if b is None:
        raise ValueError("not a base58 key: %r" % (k,))
    return (b"\x00" * 32 + b)[-32:]


def _dict(x):
    return x if isinstance(x, dict) else {}


def _list(x):
    return x if isinstance(x, list) else []


def account_keys(tx):
    """Every account of a transaction in the order its instructions index them: the message's keys, then (json
    encoding, v0) the lookup tables' writable and readonly addresses. jsonParsed lists them all as {"pubkey"}."""
    msg = _dict(_dict(_dict(tx).get("transaction")).get("message"))
    keys = _list(msg.get("accountKeys"))
    parsed = any(isinstance(k, dict) for k in keys)
    out = [k if isinstance(k, str) else (_dict(k).get("pubkey") if isinstance(k, dict) else None) for k in keys]
    if not parsed:
        la = _dict(_dict(_dict(tx).get("meta")).get("loadedAddresses"))
        out += _list(la.get("writable")) + _list(la.get("readonly"))
    return [k if isinstance(k, str) else None for k in out]


LOG_INVOKE = re.compile(r"^Program (\w+) invoke \[\d+\]$")
LOG_DONE = re.compile(r"^Program (\w+) (?:success$|failed)")


def _log_events(logs):
    """(the TradeEvent-tagged blobs printed while the pump.fun program ran, [(bytes)], other programs' tagged blobs,
    the log was truncated)."""
    out, foreign, truncated = [], 0, False
    stack = []
    for line in _list(logs):
        if not isinstance(line, str):
            continue
        m = LOG_INVOKE.match(line)
        if m:
            stack.append(m.group(1))
            continue
        m = LOG_DONE.match(line)
        if m:
            pid = m.group(1)
            if pid in stack:
                while stack and stack.pop() != pid:
                    pass
            continue
        if line.startswith("Log truncated"):
            truncated = True
            continue
        if not line.startswith("Program data: "):
            continue
        for chunk in line[len("Program data: "):].split():
            raw = b64decode(chunk)
            if raw is None or raw[:8] != TRADE_DISC:
                continue
            if stack and stack[-1] == PUMP_PROGRAM:
                out.append(raw)
            else:
                foreign += 1                            # another program printed TradeEvent bytes: never believed
    return out, foreign, truncated


def _cpi_events(tx, keys, tags=None):
    """The event-CPI blobs (tag stripped) of inner instructions to the pump.fun program, in execution order, and how
    many tagged ones other programs got (never believed); tags: a Counter of the tag's byte order seen (le / sha)."""
    out, foreign = [], 0
    groups = [g for g in _list(_dict(_dict(tx).get("meta")).get("innerInstructions")) if isinstance(g, dict)]
    groups.sort(key=lambda g: num(g.get("index")) if num(g.get("index")) is not None else 1e18)
    for g in groups:
        for ins in _list(g.get("instructions")):
            if not isinstance(ins, dict):
                continue
            data = b58decode(ins.get("data")) if isinstance(ins.get("data"), str) else None
            if data is None or data[:8] not in EVENT_CPI_TAGS or data[8:16] != TRADE_DISC:
                continue
            pid = ins.get("programId")
            if not isinstance(pid, str):
                i = ins.get("programIdIndex")
                pid = keys[i] if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(keys) else None
            if pid == PUMP_PROGRAM:
                out.append(data[8:])
                if tags is not None:
                    tags[EVENT_CPI_TAGS[data[:8]]] += 1
            else:
                foreign += 1
    return out, foreign


def _trade_of(ev, path):
    """A decoded event -> the output's trade fields (SOL and whole tokens)."""
    return {"wallet": ev["user"], "buy": ev["buy"], "sol": ev["sol"] / LAMPORTS, "tokens": ev["tok"] / TOKEN_UNITS,
            "vsol": ev["vsol"] / LAMPORTS, "vtok": ev["vtok"] / TOKEN_UNITS, "rsol": ev["rsol"] / LAMPORTS,
            "rtok": ev["rtok"] / TOKEN_UNITS, "ts": ev["ts"], "path": path, "x": ev["rtok"] == 0}


def _amount(b):
    """A token balance entry's raw amount (base units) as an int, or None."""
    ui = _dict(_dict(b).get("uiTokenAmount"))
    a = ui.get("amount")
    if isinstance(a, str) and a.isdigit():
        return int(a)
    if isinstance(a, int) and not isinstance(a, bool) and a >= 0:
        return a
    return None


def fallback_trades(tx, mint, curve, keys):
    """The trade from the balances when no event decoded: (trade or None, why not). The signer (fee payer, keys[0])
    is the trader; the side and tokens from its own change in the mint's token balances; the SOL from the curve
    account's lamports (else the signer's, less the network fee); the reserves after from the curve's token balance
    on a standard curve: that account holds the real tokens AND the 206.9 M kept for the migration (RESERVE_TOK), so
    real tokens = balance - 206.9 M, virtual tokens = real + 279.9 M (balance + 73 M), vsol = K / vtok, real SOL =
    vsol - 30, complete when no real token is left; a state newpairs.curve_sane() refuses is null instead (a
    non-standard curve: no guessed reserves)."""
    meta = _dict(_dict(tx).get("meta"))
    signer = keys[0] if keys else None
    if not signer:
        return None, "no signer"
    by_owner = collections.defaultdict(int)
    curve_tok = None
    seen = False
    for side, entries in ((-1, _list(meta.get("preTokenBalances"))), (1, _list(meta.get("postTokenBalances")))):
        for b in entries:
            if not isinstance(b, dict) or b.get("mint") != mint:
                continue
            amt = _amount(b)
            owner = b.get("owner")
            if amt is None or not isinstance(owner, str):
                continue
            seen = True
            by_owner[owner] += side * amt
            if side == 1 and curve and owner == curve:
                curve_tok = amt
    d = by_owner.get(signer, 0)
    if not d:
        return None, "no token change of the signer" if seen else "no token balance of the mint"
    pre, post = _list(meta.get("preBalances")), _list(meta.get("postBalances"))
    sol = None
    if curve and curve in keys:
        i = keys.index(curve)
        a, b = (num(pre[i]) if i < len(pre) else None), (num(post[i]) if i < len(post) else None)
        if a is not None and b is not None:
            sol = abs(b - a) / LAMPORTS
    if sol is None and pre and post:
        a, b, fee = num(pre[0]), num(post[0]), num(meta.get("fee")) or 0.0
        if a is not None and b is not None:
            sol = max(0.0, abs(a - b) - (fee if d > 0 else -fee)) / LAMPORTS
    t = {"wallet": signer, "buy": d > 0, "sol": sol if sol is not None else 0.0, "tokens": abs(d) / TOKEN_UNITS,
         "vsol": None, "vtok": None, "rsol": None, "rtok": None, "ts": None, "path": "fallback", "x": False}
    if curve_tok is not None:
        rtok = max(0.0, curve_tok / TOKEN_UNITS - RESERVE_TOK)
        vtok = rtok + VTOK_OFFSET
        vsol = newpairs.K / vtok
        rsol = max(0.0, vsol - newpairs.START_VSOL)
        if newpairs.curve_sane({"vsol": vsol, "vtok": vtok, "rsol": rsol}) is None:
            t.update(vsol=vsol, vtok=vtok, rsol=rsol, rtok=rtok, x=rtok <= 0)
    return t, None


def decode_tx(tx, mint, curve=None):
    """One getTransaction answer -> {"kind", "trades", "why", "slot", "t", "paths", "foreign", "other_mint", "dupes",
    "truncated"}. kind: "trade" (one or more trades of the mint), "no_trade" (it succeeded and traded nothing of it),
    "failed" (meta.err), "undecodable" (no meta, or an event of the mint that does not parse), "missing" (None: the
    node did not have it). trades in the order the program emitted them (each with its path). Never raises."""
    out = {"kind": "undecodable", "trades": [], "why": None, "slot": None, "t": None, "foreign": 0, "other_mint": 0,
           "dupes": 0, "truncated": False, "tags": collections.Counter()}
    try:
        return _decode(tx, mint, curve, out)
    except Exception as e:                              # noqa: BLE001 - garbage from the network never raises
        out.update(kind="undecodable", trades=[], why="decoder error: %s" % type(e).__name__)
        return out


def _decode(tx, mint, curve, out):
    if tx is None:
        out.update(kind="missing", why="no transaction (null)")
        return out
    if not isinstance(tx, dict):
        out["why"] = "not a transaction"
        return out
    slot = tx.get("slot")
    out["slot"] = slot if isinstance(slot, int) and not isinstance(slot, bool) and slot >= 0 else None
    bt = num(tx.get("blockTime"))
    out["t"] = bt
    meta = tx.get("meta")
    if not isinstance(meta, dict):
        out["why"] = "no meta"
        return out
    if meta.get("err") is not None:
        out.update(kind="failed", why="failed: %s" % json.dumps(meta.get("err"))[:80])
        return out
    keys = account_keys(tx)
    cpi, f1 = _cpi_events(tx, keys, out["tags"])
    logs, f2, out["truncated"] = _log_events(meta.get("logMessages"))
    out["foreign"] = f1 + f2
    events, bad = [], 0
    seen = collections.Counter()
    for raw in cpi:
        ev = parse_trade_event(raw)
        if ev is None:
            bad += _mint_of(raw) == mint
            continue
        if ev["mint"] != mint:
            out["other_mint"] += 1
            continue
        seen[ev["core"]] += 1
        events.append(_trade_of(ev, "event_cpi"))
    for raw in logs:
        ev = parse_trade_event(raw)
        if ev is None:
            bad += _mint_of(raw) == mint
            continue
        if ev["mint"] != mint:
            out["other_mint"] += 1
            continue
        if seen[ev["core"]] > 0:                         # the same event both ways: one trade
            seen[ev["core"]] -= 1
            out["dupes"] += 1
            continue
        events.append(_trade_of(ev, "event_log"))
    if events:
        out.update(kind="trade", trades=events)
        return out
    t, why = fallback_trades(tx, mint, curve, keys)
    if t is not None:
        out.update(kind="trade", trades=[t], why="fallback: no event of the mint decoded")
        return out
    if bad:
        out["why"] = "a TradeEvent of the mint that does not parse (%d)" % bad
        return out
    out.update(kind="no_trade", why=why)
    return out


def _mint_of(raw):
    """The mint field of an event-shaped blob too short or odd to parse, or None."""
    if isinstance(raw, (bytes, bytearray)) and len(raw) >= 40 and bytes(raw[:8]) == TRADE_DISC:
        return b58encode(raw[8:40])
    return None


# ---------------------------------------------------------------- the RPC client

class RateLimiter(object):
    """Sliding windows over a clock: at most per_ip calls in any `window` seconds, at most per_method of one method,
    and min_gap seconds between two calls. wait() sleeps until a call may go and books it.
    Additive increase, multiplicative decrease (TCP's way): slow() cuts both limits by 30 % (a 429 said we were too
    fast; the floor is `floor`), at most once a `window` (a burst of 429 answers is one signal: nine in a row are one
    overload, not nine), and ok() (every success) raises them again by 2 calls per IP and 1 per method after each
    RECOVER_OK successes in a row, never past the configured limits. A short overload costs minutes, never the rest of
    a 5-hour run (one cut a 429 for good would leave 2 calls in 10 s after six of them, a fifteenth of the speed)."""

    RECOVER_OK = 100                    # successes in a row before the limits are raised one step

    def __init__(self, per_ip=60, per_method=36, window=10.0, min_gap=0.1, clock=time.monotonic, sleep=time.sleep,
                 floor=2):
        self.per_ip, self.per_method, self.window, self.min_gap = int(per_ip), int(per_method), float(window), \
            float(min_gap)
        self.max_ip, self.max_method = self.per_ip, self.per_method
        self.clock, self.sleep, self.floor = clock, sleep, int(floor)
        self.all = collections.deque()
        self.by = collections.defaultdict(collections.deque)
        self.waited = 0.0
        self.slowed = 0
        self.raised = 0
        self.last = None
        self.last_slow = None
        self.ok_run = 0
        self.low_ip, self.low_method = self.per_ip, self.per_method

    def delay(self, method, now):
        """Seconds until a call of `method` may go at `now` (0: now)."""
        for q in [self.all] + list(self.by.values()):
            while q and q[0] <= now - self.window:
                q.popleft()
        d = 0.0
        if len(self.all) >= self.per_ip:
            d = max(d, self.all[len(self.all) - self.per_ip] + self.window - now)
        q = self.by[method]
        if len(q) >= self.per_method:
            d = max(d, q[len(q) - self.per_method] + self.window - now)
        if self.last is not None:
            d = max(d, self.last + self.min_gap - now)
        return max(0.0, d)

    def wait(self, method, deadline=None):
        while True:
            now = self.clock()
            d = self.delay(method, now)
            if d <= 1e-9:
                self.all.append(now)
                self.by[method].append(now)
                self.last = now
                return
            if deadline is not None and now + d > deadline:
                raise Budget("time")
            self.sleep(d)
            self.waited += d

    def slow(self):
        """A 429: both limits cut by 30 %, at most once a window (a burst is one signal); the successes count anew."""
        now = self.clock()
        self.ok_run = 0
        if self.last_slow is not None and now - self.last_slow < self.window:
            return
        self.last_slow = now
        self.per_ip = max(self.floor, int(self.per_ip * 0.7))
        self.per_method = max(self.floor, int(self.per_method * 0.7))
        self.low_ip, self.low_method = min(self.low_ip, self.per_ip), min(self.low_method, self.per_method)
        self.slowed += 1

    def ok(self):
        """A success: after RECOVER_OK in a row, the limits go up one step (+2 per IP, +1 per method), never past the
        configured ones."""
        self.ok_run += 1
        if self.ok_run < self.RECOVER_OK:
            return
        self.ok_run = 0
        if self.per_ip < self.max_ip or self.per_method < self.max_method:
            self.per_ip = min(self.max_ip, self.per_ip + 2)
            self.per_method = min(self.max_method, self.per_method + 1)
            self.raised += 1


def retry_after(headers):
    """An HTTP Retry-After in seconds (0 to 600), or None (absent, an HTTP date, garbage)."""
    v = num(_dict(headers).get("retry-after"))
    return v if v is not None and 0 <= v <= 600 else None


class HttpTransport(object):
    """POST to one JSON-RPC URL over one kept-alive HTTPS connection (the public node counts new connections too),
    reconnecting after an error; gzip accepted; HTTPS_PROXY honoured (a CONNECT tunnel). -> (status, {lower-case
    header: value}, body bytes); network errors raise (OSError, http.client.HTTPException)."""

    MAX_BODY = 64 * 1024 * 1024

    def __init__(self, url, timeout_s=30.0):
        p = urllib.parse.urlsplit(url)
        self.https = p.scheme == "https"
        self.host, self.port = p.hostname, p.port or (443 if self.https else 80)
        self.path = (p.path or "/") + (("?" + p.query) if p.query else "")
        self.timeout = float(timeout_s)
        self.conn = None

    def _connect(self):
        proxy = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")) if self.https else None
        if self.https:
            ctx = ssl.create_default_context()
            if proxy:
                pp = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
                conn = http.client.HTTPSConnection(pp.hostname, pp.port or 80, timeout=self.timeout, context=ctx)
                conn.set_tunnel(self.host, self.port)
            else:
                conn = http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout, context=ctx)
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        self.conn = conn

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:                           # noqa: BLE001
                pass
        self.conn = None

    def __call__(self, body):
        if self.conn is None:
            self._connect()
        try:
            self.conn.request("POST", self.path, body=body, headers={
                "Content-Type": "application/json", "Accept": "application/json", "Accept-Encoding": "gzip",
                "User-Agent": USER_AGENT, "Connection": "keep-alive"})
            r = self.conn.getresponse()
            data = r.read(self.MAX_BODY + 1)
            hd = {k.lower(): v for k, v in r.getheaders()}
        except Exception:
            self.close()
            raise
        if len(data) > self.MAX_BODY:
            self.close()
            raise http.client.HTTPException("an answer over %d bytes" % self.MAX_BODY)
        if hd.get("content-encoding", "").lower() == "gzip":
            try:
                data = gzip.decompress(data)
            except (OSError, EOFError) as e:
                raise http.client.HTTPException("a broken gzip answer: %s" % e)
        if hd.get("connection", "").lower() == "close":
            self.close()
        return r.status, hd, data


class Rpc(object):
    """Solana JSON-RPC with the public node's manners (the module's doc): the rate limiter, retries with backoff,
    Retry-After on 429, a stop on 403 or on 429 after 429, and the run's budgets (calls, wall time). transport:
    callable(body bytes) -> (status, headers, body), HttpTransport by default, a fake in the tests; clock / sleep: a
    fake clock in the tests (the limiter and the deadline share it)."""

    def __init__(self, url=PUBLIC_RPC, transport=None, limiter=None, max_calls=None, max_s=None,
                 clock=time.monotonic, sleep=time.sleep, tries=6, backoff_s=1.0, max_backoff_s=60.0, max_429=12,
                 timeout_s=30.0, seed=7):
        self.url = url
        self.transport = transport or HttpTransport(url, timeout_s)
        self.clock, self.sleep = clock, sleep
        self.limiter = limiter or RateLimiter(clock=clock, sleep=sleep)
        self.max_calls = int(max_calls) if max_calls else None
        self.deadline = clock() + float(max_s) if max_s else None
        self.tries, self.backoff_s, self.max_backoff_s = max(1, int(tries)), float(backoff_s), float(max_backoff_s)
        self.max_429 = max(1, int(max_429))
        self.rng = random.Random(seed)
        self.calls = 0
        self.by_method = collections.Counter()
        self.http = collections.Counter()               # status codes, "network", "json", "rpc <code>"
        self.retries = 0
        self.backoff_total = 0.0
        self.streak_429 = 0
        self.ok = 0
        self.ids = 0

    def budget(self):
        """None while the budget lasts, else "calls" / "time"."""
        if self.max_calls is not None and self.calls >= self.max_calls:
            return "calls"
        if self.deadline is not None and self.clock() >= self.deadline:
            return "time"
        return None

    def _pause(self, s):
        if self.deadline is not None and self.clock() + s > self.deadline:
            raise Budget("time")
        self.sleep(s)
        self.backoff_total += s

    def _backoff(self, k):
        return min(self.max_backoff_s, self.backoff_s * (2 ** k)) * (0.5 + 0.5 * self.rng.random())

    def call(self, method, params):
        """The result of one JSON-RPC call (may be None: getTransaction of an unknown signature). Raises Budget,
        Blocked or RpcError."""
        err = None
        for k in range(self.tries):
            why = self.budget()
            if why:
                raise Budget(why)
            self.limiter.wait(method, self.deadline)
            self.calls += 1
            self.by_method[method] += 1
            self.ids += 1
            body = json.dumps({"jsonrpc": "2.0", "id": self.ids, "method": method, "params": params}).encode()
            try:
                st, hd, raw = self.transport(body)
            except (OSError, http.client.HTTPException, ValueError) as e:
                self.http["network"] += 1
                err = "network: %s: %s" % (type(e).__name__, str(e)[:120])
                self.retries += 1
                self._pause(self._backoff(k))
                continue
            self.http[st] += 1
            if st == 429:
                self._on_429(hd, k)
                err = "HTTP 429"
                continue
            if st in (401, 403):
                raise Blocked("HTTP %s from the RPC node: it refuses this client%s" % (st, _snippet(raw)))
            if st >= 500 or st in (408, 425):
                err = "HTTP %s" % st
                self.retries += 1
                self._pause(self._backoff(k))
                continue
            if st != 200:
                raise RpcError("HTTP %s%s" % (st, _snippet(raw)))
            try:
                doc = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
            except (ValueError, UnicodeDecodeError, AttributeError):
                doc = None
            if not isinstance(doc, dict):
                self.http["json"] += 1
                err = "not a JSON-RPC answer"
                self.retries += 1
                self._pause(self._backoff(k))
                continue
            e = doc.get("error")
            if e is not None:
                code = _dict(e).get("code")
                code = code if isinstance(code, int) and not isinstance(code, bool) else None
                self.http["rpc %s" % code] += 1
                msg = str(_dict(e).get("message") or e)[:160]
                if code in (429, -32429):
                    self._on_429(hd, k)
                    err = "JSON-RPC 429: %s" % msg
                    continue
                if code in TRANSIENT:
                    err = "JSON-RPC %s: %s" % (code, msg)
                    self.retries += 1
                    self._pause(self._backoff(k))
                    continue
                raise RpcError("JSON-RPC %s: %s" % (code, msg))
            self.streak_429 = 0
            self.ok += 1
            if callable(getattr(self.limiter, "ok", None)):
                self.limiter.ok()
            return doc.get("result")
        raise RpcError("gave up after %d tries (%s)" % (self.tries, err))

    def _on_429(self, hd, k):
        self.streak_429 += 1
        self.retries += 1
        if self.streak_429 == 1:                        # a streak of 429 is one overload: one cut (its back-off and
            self.limiter.slow()                         # Retry-After do the rest), however long it lasts
        if self.streak_429 >= self.max_429:
            raise Blocked("%d answers in a row were 429 (too many requests): the run stops rather than hammer the "
                          "node" % self.streak_429)
        ra = retry_after(hd)
        self._pause(ra if ra is not None else self._backoff(k))

    def stats(self):
        return {"calls": self.calls, "ok": self.ok, "by_method": dict(self.by_method),
                "answers": {str(k): v for k, v in self.http.items()}, "retries": self.retries,
                "backoff_s": round(self.backoff_total, 1), "limiter_wait_s": round(self.limiter.waited, 1),
                "slowed": self.limiter.slowed, "raised": getattr(self.limiter, "raised", 0),
                "per_ip": self.limiter.per_ip, "per_method": self.limiter.per_method,
                "lowest_per_ip": getattr(self.limiter, "low_ip", self.limiter.per_ip),
                "lowest_per_method": getattr(self.limiter, "low_method", self.limiter.per_method)}


def _snippet(raw):
    try:
        s = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    except Exception:                                   # noqa: BLE001
        return ""
    s = " ".join(s.split())[:160]
    return (": " + s) if s else ""


# ---------------------------------------------------------------- the coins of the tapes

def tape_coins(folder, cfg=None):
    """The tapes' coins as the study's universe, streamed file by file (the readings are never kept: a day of tape is
    hundreds of MB): -> (coins {mint: {"mint", "curve", "t0", "creator", "symbol", "sol_usd", "skip"}}, the system
    lines (start / hb / sol / stop), counts). skip is None for a WATCHED coin (newpairs.coin_from_create lets it
    through with its run's settings, and no "dec" skip line), else why not."""
    cfg = cfg if cfg is not None else bot.load_config(bot.CONFIG)
    creates, skipped, system = {}, {}, []
    n = collections.Counter()
    for _, path in recorder.tape_files(folder, deep=True):
        n["files"] += 1
        for obj in recorder.read_lines(path):
            k, m = obj.get("k"), obj.get("m")
            if m is None:
                if k in ("start", "hb", "sol", "stop"):
                    system.append(obj)
                continue
            if not isinstance(m, str) or not m:
                continue
            if k == "create":
                old = creates.get(m)
                if old is None or num(obj.get("t")) < num(old.get("t")):
                    creates[m] = obj                    # an hour two jobs shared: the earliest copy
            elif k == "dec" and obj.get("d") == "skip":
                skipped.setdefault(m, str(obj.get("why") or "skip"))
    system.sort(key=lambda x: float(x["t"]))
    mk = study.Market(system, cfg).finish()
    coins = {}
    for m, cr in creates.items():
        t0 = num(cr.get("t"))
        if t0 is None:
            n["bad_create"] += 1
            continue
        ev = dict(cr)
        ev.update(mint=m, txType="create")
        if "traderPublicKey" not in ev and isinstance(cr.get("creator"), str):
            ev["traderPublicKey"] = cr["creator"]
        coin, why = newpairs.coin_from_create(ev, t0, mk.cfg_at(t0))
        if coin is None:
            n["bad_create"] += 1
            continue
        why = why or skipped.get(m)
        curve = cr.get("bondingCurveKey") if isinstance(cr.get("bondingCurveKey"), str) else None
        if why is None and not (curve and b58decode(curve) is not None and len(b58decode(curve)) == 32):
            why = "no usable bonding curve key"
        coins[m] = {"mint": m, "curve": curve, "t0": coin.t0, "creator": coin.creator, "symbol": coin.symbol,
                    "sol_usd": round(mk.sol_at(coin.t0), 4) if mk.sol_v else None, "skip": why}
        n["watched" if why is None else "skipped"] += 1
    n["creates"] = len(coins)
    return coins, system, dict(n)


def sample(mints, n, seed, done=()):
    """N mints UNIFORMLY AT RANDOM, never by outcome: the mints sorted (a fixed order that says nothing about a coin),
    shuffled by random.Random(seed), the ones in `done` left out, the first n. It takes mints only: whatever a coin
    did after its create cannot reach the pick."""
    order = sorted(set(m for m in mints if isinstance(m, str)))
    random.Random(seed).shuffle(order)
    done = set(done)
    return [m for m in order if m not in done][:max(0, int(n))]


def read_trades(folder, trades=True):
    """Every trades file under folder (each run's OUT/<tag>/trades.jsonl, the pulled artifacts' too): -> (coin summary
    lines by mint [a list: one per run that fetched it], trade lines by mint; {} when trades is False: the fetch only
    needs to know which coins are done). Each line gets "_src", its file's folder under `folder`: a coin's trades are
    read from the same run as the summary chosen for it. Lines that are not ours are skipped."""
    summaries, found = collections.defaultdict(list), collections.defaultdict(list)
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for name in sorted(names):
            if not name.endswith(".jsonl") or name.startswith("probe_raw"):
                continue
            try:
                with open(os.path.join(root, name), "rb") as fh:
                    raw = fh.read()
            except OSError:
                continue
            src = os.path.relpath(os.path.join(root, name), folder)
            for ln in raw.split(b"\n"):
                ln = ln.strip()
                if not ln or (not trades and b'"k":"coin"' not in ln and b'"k": "coin"' not in ln):
                    continue
                try:
                    obj = json.loads(ln.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if not isinstance(obj, dict) or not isinstance(obj.get("mint"), str):
                    continue
                obj["_src"] = src
                if obj.get("k") == "coin":
                    summaries[obj["mint"]].append(obj)
                elif obj.get("k") == "trade" and trades:
                    found[obj["mint"]].append(obj)
    return dict(summaries), dict(found)


def is_done(s, window_s=None, slack_s=None):
    """A summary that needs no new fetch: complete, or over the transaction cap (a retry would stop there again), and
    (window_s / slack_s given: this run's) fetched with at least this window after the create and from at least this
    far before it: a run with a longer --window-s fetches the shorter ones again, never mixes them in silently. A
    probe's never is (the probe checks the decoder: the full run fetches its coins again, and the study never uses
    it)."""
    if not isinstance(s, dict) or s.get("probe"):
        return False
    why = str(s.get("why") or "")
    if not (s.get("complete") is True or why.split(":")[0] in FINAL_WHY):
        return False
    if window_s is not None and not (num(s.get("window_s")) or 0.0) >= float(window_s) - 1e-6:
        return False
    if slack_s is not None:
        t0, lo = num(s.get("t0")), num(s.get("lo"))
        if t0 is None or lo is None or lo > t0 - float(slack_s) + 1e-6:
            return False
    return True


# ---------------------------------------------------------------- one coin

def fetch_coin(rpc, coin, window_s=600.0, slack_s=120.0, max_tx=5000, max_pages=100, encoding="json", show=None,
               raw_keep=None):
    """Every trade of one coin in [t0 - slack_s, t0 + window_s] -> (trade lines, its summary line). Budget and Blocked
    end it early: the summary says so (and how far it got: covered_to) and the exception goes on to the caller, in
    the summary's "_stop". show(text): the probe's verbose lines; raw_keep(kind, tx): the probe's raw dumps."""
    t0 = float(coin["t0"])
    lo, hi = t0 - float(slack_s), t0 + float(window_s)
    calls0 = rpc.calls
    summ = {"k": "coin", "mint": coin["mint"], "curve": coin["curve"], "t0": t0, "creator": coin.get("creator"),
            "symbol": coin.get("symbol"), "sol_usd": coin.get("sol_usd"), "window_s": float(window_s), "lo": lo,
            "hi": hi, "sigs": 0, "txs": 0, "trades": 0, "buys": 0, "sells": 0, "failed_tx": 0, "missing": 0,
            "pages": 0, "calls": 0, "paths": {p: 0 for p in PATHS}, "tx_kinds": {k: 0 for k in TX_KINDS},
            "foreign": 0, "other_mint": 0, "dupes": 0, "truncated": 0, "cpi_tags": {"le": 0, "sha": 0},
            "chain": [0, 0], "complete": False,
            "why": None, "covered_to": None, "create_slot": None, "create_t": None, "first_slot": None,
            "first_t": None}
    lines = []
    stop = None
    sigs = []
    try:
        before, reached, oldest, oldest_ok = None, False, None, None
        while not reached:
            if summ["pages"] >= max_pages:
                summ["why"] = "pages: over %d signature pages (busy after its window: tried again next run)" % max_pages
                break
            opts = {"limit": PAGE_LIMIT, "commitment": "confirmed"}
            if before:
                opts["before"] = before
            page = rpc.call("getSignaturesForAddress", [coin["curve"], opts])
            summ["pages"] += 1
            if not isinstance(page, list):
                summ["why"] = "error: a signature page that is not a list"
                break
            last = None
            for e in page:
                if not isinstance(e, dict) or not isinstance(e.get("signature"), str):
                    continue
                last = oldest = e
                if e.get("err") is None:
                    oldest_ok = e                       # the oldest that did not fail (a failed snipe can be older)
                bt = num(e.get("blockTime"))
                if bt is not None and bt > hi:
                    continue
                if bt is not None and bt < lo:
                    reached = True
                    break
                sigs.append(e)
            if not reached and len(page) < PAGE_LIMIT:
                reached = True                          # the account's history starts here: its first is the create
                # (the last page can be empty: the one before ended it). Only when that first transaction that did
                # not fail IS the create's time: none at all (the node keeps no history this old, or the tape's curve
                # key is not this coin's) or one past t0 + CREATE_LATE_S (the node's ledger starts later: the early
                # buyers, the very wallets studied, would be missing) is an error, never "complete", and the coin is
                # fetched again next run. The create's slot and time are that transaction's, never a failed sniper's.
                ct = num(oldest_ok.get("blockTime")) if oldest_ok is not None else None
                if oldest_ok is None:
                    summ["why"] = "error: no signature for the curve (no history on this node, or not this coin's curve)"
                    break
                if ct is None or ct > t0 + CREATE_LATE_S:
                    summ["why"] = ("error: the history starts %+.0f s after the create (the node lacks its start)" % (
                        ct - t0) if ct is not None else "error: the history's first transaction has no time")
                    break
                sl = oldest_ok.get("slot")
                summ["create_slot"] = sl if isinstance(sl, int) and not isinstance(sl, bool) else None
                summ["create_t"] = ct
            if not reached:
                if last is None:
                    summ["why"] = "error: a full page without a signature"
                    break
                before = last["signature"]
                lbt = num(last.get("blockTime"))
                if summ["pages"] == 1 and lbt is not None and lbt > hi + JUMP_AFTER_S:
                    jump = _jump(rpc, last, hi, summ)       # busy long after its window: start near it instead
                    if jump is not None:
                        before = jump
        if summ["why"] is None:
            sigs.reverse()                              # the oldest first
            summ["sigs"] = len(sigs)
            stop = _fetch_txs(rpc, coin, sigs, summ, lines, max_tx, encoding, show, raw_keep)
    except (Budget, Blocked) as e:
        stop = e
        summ["why"] = ("budget: %s" % e) if isinstance(e, Budget) else "blocked: %s" % e
    except RpcError as e:
        summ["why"] = "error: %s" % str(e)[:200]
    summ["calls"] = rpc.calls - calls0
    if summ["why"] is None:
        summ["complete"] = True
        summ["covered_to"] = hi
    elif summ["covered_to"] is None:
        summ["covered_to"] = lo if not lines else summ["covered_to"]
    summ["trades"] = len(lines)
    summ["buys"] = sum(1 for x in lines if x["buy"])
    summ["sells"] = summ["trades"] - summ["buys"]
    if lines:
        summ["first_slot"], summ["first_t"] = lines[0]["slot"], lines[0]["t"]
    summ["_stop"] = stop
    return lines, summ


def _jump(rpc, last, hi, summ):
    """A coin still busy long after its window (its first page of 1000 signatures ends more than JUMP_AFTER_S past the
    window): rather than page back through everything after it (up to max_pages calls, and a coin dropped by what it
    did later), a signature from a block about JUMP_PAD_S after the window's end, for getSignaturesForAddress's
    `before` (any signature works there: the node resolves its slot). The slot is estimated from that page's oldest
    (slot, blockTime) at SLOT_S a slot, then corrected by getBlockTime (at most 4 asks; a skipped slot: the next one)
    until its time is past hi + 5 s and within 2 minutes after the target (never before the window's end: no trade
    of the window can be skipped), then getBlock(slot, transactionDetails "signatures") gives one of its signatures.
    Any failure (an RPC error, no such block, an odd answer) -> None: the paging goes on as before. Budget and Blocked
    go on to the caller. Counted in the summary ("jumps")."""
    s_a, t_a = last.get("slot"), num(last.get("blockTime"))
    if not isinstance(s_a, int) or isinstance(s_a, bool) or t_a is None:
        return None
    target = hi + JUMP_PAD_S
    slot = s_a - int((t_a - target) / SLOT_S)
    t = None
    try:
        for _ in range(4):
            if slot <= 0:
                return None
            try:
                t = num(rpc.call("getBlockTime", [slot]))
            except RpcError:
                t = None                                # a skipped slot, or none kept: the next one
            if t is None:
                slot += 1
                continue
            if hi + 5.0 <= t <= target + 120.0:
                break
            slot -= int((t - target) / SLOT_S) or (-1 if t < target else 1)
            t = None
        if t is None:
            return None
        blk = rpc.call("getBlock", [slot, {"transactionDetails": "signatures", "rewards": False,
                                           "maxSupportedTransactionVersion": 0, "commitment": "confirmed"}])
    except RpcError:
        return None
    sigs = _dict(blk).get("signatures")
    sig = next((x for x in _list(sigs) if isinstance(x, str) and b58decode(x) is not None), None)
    if sig is not None:
        summ["jumps"] = summ.get("jumps", 0) + 1
    return sig


def _fetch_txs(rpc, coin, sigs, summ, lines, max_tx, encoding, show, raw_keep):
    """getTransaction for each signature (the oldest first) into lines; the summary's counts. -> the Budget / Blocked
    that stopped it, or None. A transaction the node answers null for is asked again once at the end (a node behind,
    a lost answer); still null it is "missing". covered_to: the blockTime of the first transaction not read (cut by
    the cap or the budget, missing, or still waiting for its second ask): every trade before it is in the file."""
    mint, curve = coin["mint"], coin["curve"]
    opts = {"encoding": encoding, "maxSupportedTransactionVersion": 0, "commitment": "confirmed"}
    fetched = 0
    prev = None                                         # the last trade with reserves: does the next one chain?
    waiting = {}                                        # signature -> blockTime: null once, asked again at the end
    last_bt = summ["lo"]

    def cut(bt, why):
        if summ["why"] is None:
            summ["why"] = why
        b = min([x for x in [bt] + list(waiting.values()) if x is not None] or [summ["lo"]])
        summ["covered_to"] = b if summ["covered_to"] is None else min(summ["covered_to"], b)

    pending = list(enumerate(sigs))
    k = 0
    while k < len(pending):
        pos, e = pending[k]
        k += 1
        sig = e["signature"]
        bt = num(e.get("blockTime"))
        if bt is None:
            bt = last_bt                                # no blockTime in the list: no later than the one before it
        last_bt = bt
        if e.get("err") is not None:
            summ["failed_tx"] += 1
            summ["tx_kinds"]["failed"] += 1
            continue
        if fetched >= max_tx:
            cut(bt, "cap: %d transactions" % max_tx)
            break
        try:
            tx = rpc.call("getTransaction", [sig, opts])
        except (Budget, Blocked) as ex:
            cut(bt, ("budget: %s" % ex) if isinstance(ex, Budget) else "blocked: %s" % ex)
            return ex
        except RpcError as ex:
            tx = None
            if show:
                show("    %s: %s" % (sig[:16], ex))
        fetched += 1
        if tx is None and sig not in waiting and not e.get("_again"):
            waiting[sig] = bt
            pending.append((pos, dict(e, _again=True)))
            continue
        waiting.pop(sig, None)
        d = decode_tx(tx, mint, curve)
        if d["t"] is None:
            d["t"] = num(e.get("blockTime"))
        if d["slot"] is None:
            d["slot"] = e.get("slot") if isinstance(e.get("slot"), int) and not isinstance(e.get("slot"), bool) \
                else None
        summ["txs"] += 1
        summ["tx_kinds"][d["kind"]] += 1
        for f in ("foreign", "other_mint", "dupes"):
            summ[f] += d[f]
        summ["truncated"] += 1 if d["truncated"] else 0
        for tg, c in d["tags"].items():
            summ["cpi_tags"][tg] += c
        if d["kind"] == "missing":
            summ["missing"] += 1
            cut(bt, "missing")
        if raw_keep is not None:
            raw_keep(d["kind"] if d["kind"] != "trade" else d["trades"][0]["path"], sig, tx)
        for ix, t in enumerate(d["trades"]):
            line = {"k": "trade", "mint": mint, "sig": sig, "slot": d["slot"], "t": d["t"], "wallet": t["wallet"],
                    "buy": bool(t["buy"]), "sol": rnd(t["sol"], 9), "tokens": rnd(t["tokens"], 6),
                    "vsol": rnd(t["vsol"], 9), "vtok": rnd(t["vtok"], 6), "rsol": rnd(t["rsol"], 9),
                    "path": t["path"], "ix": ix, "pos": pos}
            if t["x"]:
                line["x"] = 1
            summ["paths"][t["path"]] += 1
            ok = None
            if prev is not None and t["rsol"] is not None and prev["rsol"] is not None:
                want = prev["rsol"] + (t["sol"] if t["buy"] else -t["sol"])
                ok = abs(want - t["rsol"]) <= 2e-9 + 1e-12 * abs(want)
                summ["chain"][0] += 1 if ok else 0
                summ["chain"][1] += 1
            if t["rsol"] is not None:
                prev = t
            lines.append(line)
            if show:
                show("    %s slot %s %s %s %-4s %s %.4f SOL %s tokens · after: vsol %s vtok %s rsol %s%s%s" % (
                    sig[:12], d["slot"], ("%+.0f s" % (d["t"] - coin["t0"])) if d["t"] is not None else "?",
                    t["path"], "BUY" if t["buy"] else "SELL", t["wallet"][:8], t["sol"], "{:,.0f}".format(t["tokens"]),
                    _g(t["vsol"]), _g(t["vtok"]), _g(t["rsol"]),
                    "" if ok is None else (" · chains" if ok else " · DOES NOT CHAIN"),
                    _std_note(t)))
        if show and d["kind"] != "trade":
            show("    %s slot %s: %s%s" % (sig[:12], d["slot"], d["kind"], (" (%s)" % d["why"]) if d["why"] else ""))
    if summ["missing"] and summ["why"] == "missing":
        summ["why"] = "missing %d" % summ["missing"]
    return None


def _g(x):
    return "-" if x is None else "%.6g" % x


def _std_note(t):
    """The probe's check that the event's reserves are a standard curve's (vsol = 30 + real SOL, k = 30 x 1.073 B)."""
    if t["vsol"] is None:
        return ""
    why = newpairs.curve_sane({"vsol": t["vsol"], "vtok": t["vtok"], "rsol": t["rsol"]})
    return "" if why is None else " · ODD CURVE: %s" % why


# ---------------------------------------------------------------- the fetch

def fetch(tapes, out, window_s=600.0, max_coins=1200, seed=7, max_minutes=300.0, max_calls=100000, probe=0, rpc=None,
          tag=None, now=None, say=print, cfg=None, slack_s=120.0, max_tx=5000, max_pages=100, encoding="json"):
    """The whole fetch (the module's doc) -> its report dict. rpc: an Rpc (the tests' fake transport and clock)."""
    now = time.time() if now is None else float(now)
    tag = tag or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    coins, _, counts = tape_coins(tapes, cfg)
    summaries, _ = read_trades(out, trades=False) if os.path.isdir(out) else ({}, {})
    done = {m for m, ss in summaries.items() if any(is_done(s, window_s, slack_s) for s in ss)}
    fresh = {m for m, c in coins.items() if c["skip"] is None and c["t0"] + window_s + 60.0 > now}
    watched = [m for m, c in coins.items() if c["skip"] is None and m not in fresh]
    n = int(probe) if probe else int(max_coins)
    pick = sample(watched, n, seed, done)
    rep = {"tag": tag, "tapes": tapes, "out": out, "settings": {
        "window_s": window_s, "slack_s": slack_s, "max_coins": max_coins, "seed": seed, "max_minutes": max_minutes,
        "max_calls": max_calls, "probe": probe, "max_tx": max_tx, "max_pages": max_pages, "encoding": encoding},
        "tape": counts, "watched": len(watched), "too_fresh": len(fresh),
        "done_before": len(done & set(watched)), "picked": len(pick), "coins": [],
        "totals": {"trades": 0, "paths": {p: 0 for p in PATHS}, "tx_kinds": {k: 0 for k in TX_KINDS}, "complete": 0,
                   "partial": collections.Counter(), "chain": [0, 0], "foreign": 0, "truncated": 0,
                   "cpi_tags": {"le": 0, "sha": 0}}}
    say("wallets · %d watched coins on the tapes (%d skipped at their create, %d too fresh), %d fetched before; %d "
        "picked uniformly at random (seed %s)%s" % (len(watched), counts.get("skipped", 0), len(fresh),
                                                    rep["done_before"], len(pick), seed,
                                                    " · PROBE: every transaction shown" if probe else ""))
    if not pick:
        rep["stopped"] = "nothing to fetch"
        return rep
    dest = os.path.join(out, tag)
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, "trades.jsonl")
    if rpc is None:
        rpc = Rpc(max_calls=max_calls, max_s=float(max_minutes) * 60.0)
    raw_kept = collections.Counter()
    raw_path = os.path.join(dest, "probe_raw.jsonl")

    def keep(kind, sig, tx):
        if raw_kept[kind] >= (5 if kind in ("undecodable", "missing", "fallback") else 2):
            return
        raw_kept[kind] += 1
        with open(raw_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": kind, "sig": sig, "tx": tx}, ensure_ascii=False) + "\n")

    tot = rep["totals"]
    stop = None
    wall = time.monotonic()
    t_start = rpc.clock()
    for i, m in enumerate(pick):
        c = coins[m]
        if probe:
            say("probe · coin %d/%d %s %s (curve %s), created %s" % (i + 1, len(pick), c["symbol"], m, c["curve"],
                                                                     iso(c["t0"])))
        lines, summ = fetch_coin(rpc, c, window_s, slack_s, max_tx, max_pages, encoding,
                                 show=say if probe else None, raw_keep=keep if probe else None)
        stop = summ.pop("_stop")
        summ["tag"] = tag
        if probe:
            summ["probe"] = True                        # a decoder check: never "done", never in the study
        summ["fetched"] = iso(now + (time.monotonic() - wall))
        if summ["pages"] or lines:
            with open(path, "a", encoding="utf-8") as fh:
                for x in lines:
                    fh.write(json.dumps(x, separators=(",", ":")) + "\n")
                fh.write(json.dumps(summ, separators=(",", ":")) + "\n")
        tot["trades"] += summ["trades"]
        for p in PATHS:
            tot["paths"][p] += summ["paths"][p]
        for k in TX_KINDS:
            tot["tx_kinds"][k] += summ["tx_kinds"][k]
        tot["chain"][0] += summ["chain"][0]
        tot["chain"][1] += summ["chain"][1]
        tot["foreign"] += summ["foreign"]
        tot["truncated"] += summ["truncated"]
        for tg in ("le", "sha"):
            tot["cpi_tags"][tg] += summ["cpi_tags"][tg]
        if summ["complete"]:
            tot["complete"] += 1
        else:
            tot["partial"][str(summ["why"]).split(":")[0]] += 1
        rep["coins"].append({k: summ[k] for k in ("mint", "symbol", "sigs", "txs", "trades", "pages", "calls",
                                                  "complete", "why")})
        rep["pace"] = pace(rep["coins"], rpc, t_start, len(pick))
        if probe or (i + 1) % 25 == 0 or stop is not None:
            say("wallets · %d/%d coins: %s %s — %d signatures in the window, %d transactions, %d trades, %d pages, "
                "%d calls%s · %s" % (i + 1, len(pick), c["symbol"], m[:8], summ["sigs"], summ["txs"], summ["trades"],
                                     summ["pages"], summ["calls"], "" if summ["complete"] else " · NOT COMPLETE: %s" %
                                     summ["why"], pace_text(rep["pace"])))
        if stop is not None:
            break
    rep["stopped"] = str(stop) if stop is not None else None
    rep["stopped_kind"] = type(stop).__name__ if stop is not None else None
    rep["rpc"] = rpc.stats()
    tot["partial"] = dict(tot["partial"])
    rep["fetched"] = len(rep["coins"])
    rep["file"] = path
    say(summary_text(rep))
    return rep


def pace(coins, rpc, t_start, picked):
    """How fast this run goes and where it ends (the time budget, not the calls, binds on the public node: about 3
    getTransaction a second at --per-method 36, so a 300-minute run reads about 54 000 transactions, a few hundred
    coins; 1200 take several runs): {"coins", "minutes", "coins_per_hour", "tx_per_coin" (getTransaction calls a
    coin, its pages besides), "calls_per_coin", "minutes_left", "projected" (the coins done when the deadline comes
    at this pace, at most the ones picked)}."""
    done = len(coins)
    mins = max(0.0, (rpc.clock() - t_start) / 60.0)
    calls = sum(c.get("calls") or 0 for c in coins)
    txs = sum(c.get("txs") or 0 for c in coins)
    left = max(0.0, (rpc.deadline - rpc.clock()) / 60.0) if rpc.deadline is not None else None
    per_h = done / (mins / 60.0) if mins > 0 else None
    proj = None
    if per_h is not None and left is not None:
        proj = int(min(picked, done + per_h * left / 60.0))
    return {"coins": done, "minutes": round(mins, 1), "coins_per_hour": rnd(per_h, 1),
            "tx_per_coin": rnd(txs / done, 1) if done else None, "calls_per_coin": rnd(calls / done, 1) if done else None,
            "minutes_left": rnd(left, 1), "projected": proj, "picked": picked}


def pace_text(p):
    if not p or not p.get("coins"):
        return "pace: -"
    return "pace %s coins/h, %s transactions a coin, %s min left: about %s of %d coins by the deadline" % (
        "-" if p["coins_per_hour"] is None else "%.0f" % p["coins_per_hour"], p["tx_per_coin"],
        "-" if p["minutes_left"] is None else "%.0f" % p["minutes_left"],
        "-" if p["projected"] is None else p["projected"], p["picked"])


def summary_text(rep):
    tot = rep["totals"]
    tk, pa = tot["tx_kinds"], tot["paths"]
    ch = tot["chain"]
    r = rep.get("rpc") or {}
    return ("wallets · %d of %d picked coins fetched: %d complete%s · %d transactions: %d with a trade, %d without "
            "one, %d failed, %d undecodable, %d missing · %d trades: event_log %d, event_cpi %d (its tag in "
            "little-endian bytes %d, in the hash's order %d), fallback %d · "
            "reserves chain %s · %d fake events from other programs ignored%s · %d RPC calls (%s), %d retries, "
            "429 slowed the limiter %d times%s" % (
                rep["fetched"], rep["picked"], tot["complete"],
                (" (not complete: %s)" % ", ".join("%s %d" % kv for kv in sorted(tot["partial"].items())))
                if tot["partial"] else "", sum(tk.values()), tk["trade"], tk["no_trade"], tk["failed"],
                tk["undecodable"], tk["missing"], tot["trades"], pa["event_log"], pa["event_cpi"],
                tot["cpi_tags"]["le"], tot["cpi_tags"]["sha"], pa["fallback"],
                ("%d of %d (%.1f %%)" % (ch[0], ch[1], 100.0 * ch[0] / ch[1])) if ch[1] else "-",
                tot["foreign"], (" · %d logs truncated" % tot["truncated"]) if tot["truncated"] else "",
                r.get("calls", 0), ", ".join("%s %d" % kv for kv in sorted((r.get("by_method") or {}).items())),
                r.get("retries", 0), r.get("slowed", 0),
                (" · STOPPED: %s" % rep["stopped"]) if rep.get("stopped") else "")) + (
        " · %s" % pace_text(rep.get("pace")) if rep.get("pace") else "")


def fetch_markdown(rep):
    out = ["## Wallets (memebot/wallets.py fetch)", ""]
    out.append(summary_text(rep).replace("|", "\\|"))
    out.append("")
    out.append("Coins picked uniformly at random from the tapes' watched coins (seed %s), never by outcome; window "
               "%g s after each create." % (rep["settings"]["seed"], rep["settings"]["window_s"]))
    return "\n".join(out) + "\n\n"


# ---------------------------------------------------------------- pull: the earlier runs' trades

TRADES_RE = re.compile(r"^trades-(\d+)(?:-(\d+))?$")
PREFIXES = ("trades", "copystudy")                    # pull's artifacts: the trades, or the earlier studies (their looks)


def artifact_re(prefix):
    return TRADES_RE if prefix == "trades" else re.compile(r"^%s-(\d+)(?:-(\d+))?$" % re.escape(prefix))


def pull(api, repo, out, workflow="wallets.yml", branch=None, say=print, warn=None, skip_run=None, prefix="trades"):
    """The artifacts <prefix>-<run id> of --workflow's own runs (prefix "trades": the trades; "copystudy": the earlier
    studies' reports, each one a look at held-out data for copystudy.py --looks), each into OUT/<run id>/ (one
    already there is kept: it was pulled before; a re-run attempt pulls its own run's first artifact too and goes on
    from it, its upload then replacing that artifact with both). Only the workflow's workflow_dispatch / schedule runs
    of this repository on its default branch (fetch_tapes.not_the_bot). -> the manifest."""
    name_re = artifact_re(prefix)
    warn = warn or (lambda msg: say("warning: " + msg))
    man = {"repo": repo, "workflow": workflow, "pulled": [], "kept": [], "skipped": [], "failed": []}
    if branch is None:
        try:
            doc, _ = api.get_json("/repos/%s" % repo)
            branch = str(doc.get("default_branch") or "") or None
        except fetch_tapes.ApiError as e:
            warn("the repository's default branch could not be read (%s): runs on any branch are taken" % e)
    elif branch == "*":
        branch = None
    wf_id, wf_path = None, ".github/workflows/" + workflow
    try:
        wf, _ = api.get_json("/repos/%s/actions/workflows/%s" % (repo, urllib.parse.quote(workflow)))
        wf_id = wf.get("id")
        wf_path = str(wf.get("path") or wf_path).split("@")[0]
    except fetch_tapes.ApiError as e:
        if e.status != 404:
            raise
        warn("no workflow %s in %s (HTTP 404): its runs are matched by path only" % (workflow, repo))
    best = {}
    for a in api.pages("/repos/%s/actions/artifacts" % repo, "artifacts", warn=warn):
        m = name_re.match(str(a.get("name") or ""))
        if not m or a.get("expired"):
            continue
        rid = int(m.group(1))
        if skip_run is not None and rid == int(skip_run):
            continue
        old = best.get(a["name"])
        if old is None or str(a.get("created_at") or "") > str(old.get("created_at") or ""):
            best[a["name"]] = a
    os.makedirs(out, exist_ok=True)
    runs = {}
    for name in sorted(best):
        a = best[name]
        rid = int(name_re.match(name).group(1))
        dest = os.path.join(out, name[len(prefix) + 1:])
        if os.path.isdir(dest) and os.listdir(dest):
            man["kept"].append(name)
            continue
        if rid not in runs:
            try:
                runs[rid], _ = api.get_json("/repos/%s/actions/runs/%d" % (repo, rid))
            except fetch_tapes.ApiError as e:
                runs[rid] = {"_error": str(e)}
        run = runs[rid]
        if run.get("_error"):
            man["failed"].append("%s: its run could not be read (%s)" % (name, run["_error"]))
            continue
        path = str(run.get("path") or "").split("@")[0]
        if not ((wf_id is not None and run.get("workflow_id") == wf_id) or path == wf_path):
            man["skipped"].append("%s: another workflow" % name)
            continue
        why = fetch_tapes.not_the_bot(run, repo, branch)
        if why is not None:
            man["skipped"].append("%s: %s" % (name, why))
            continue
        url = a.get("archive_download_url") or "/repos/%s/actions/artifacts/%s/zip" % (repo, a.get("id"))
        try:
            files = fetch_tapes.extract(api.download(url), dest)
        except Exception as e:                          # noqa: BLE001 - one artifact never stops the others
            shutil.rmtree(dest, ignore_errors=True)
            man["failed"].append("%s: %s: %s" % (name, type(e).__name__, e))
            warn("%s not downloaded: %s: %s" % (name, type(e).__name__, e))
            continue
        man["pulled"].append({"name": name, "dir": dest, "files": len(files)})
    say("pull · %d %s artifacts of %s downloaded into %s, %d already there, %d left out, %d failed" % (
        len(man["pulled"]), prefix, workflow, out, len(man["kept"]), len(man["skipped"]), len(man["failed"])))
    return man


# ---------------------------------------------------------------- command line

def _pos(ap, name, v, kind=float, lo=0.0):
    try:
        x = kind(str(v).strip())
    except ValueError:
        ap.error("--%s: a number (got %r)" % (name, v))
    if not (x >= lo and math.isfinite(float(x))):
        ap.error("--%s must be at least %g (got %r)" % (name, lo, v))
    return x


def main(argv=None, rpc=None, api=None, now=None, say=print):
    ap = argparse.ArgumentParser(description="Meme Bot: the new coins' trades from Solana's public RPC (paper "
                                             "research, read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="the trades of coins picked at random from the tapes' watched coins")
    f.add_argument("--tapes", required=True, help="a folder of tapes (one subfolder per job works too)")
    f.add_argument("--out", required=True, help="the trades folder: OUT/<tag>/trades.jsonl; earlier runs' are read "
                                                "to skip their coins")
    f.add_argument("--window-s", default="600")
    f.add_argument("--max-coins", default="1200")
    f.add_argument("--seed", default="7")
    f.add_argument("--max-minutes", default="300")
    f.add_argument("--max-calls", default="100000")
    f.add_argument("--probe", default="0", help="K > 0: K coins only, every transaction shown (check the decoder)")
    f.add_argument("--tag", help="the run's subfolder (default: the UTC time)")
    f.add_argument("--rpc", default=PUBLIC_RPC)
    f.add_argument("--encoding", choices=("json", "jsonParsed"), default="json")
    f.add_argument("--slack-s", default="120")
    f.add_argument("--max-tx", default="5000", help="transactions per coin at most (a busier coin is cut: 'cap')")
    f.add_argument("--max-pages", default="100")
    f.add_argument("--per-ip", default="60", help="calls in any 10 s at most (the public node allows about 100)")
    f.add_argument("--per-method", default="36", help="calls of one method in any 10 s (the public node: 40)")
    f.add_argument("--min-gap-s", default="0.1")
    f.add_argument("--timeout-s", default="30")
    f.add_argument("--report", help="write the fetch's report (JSON) here")
    f.add_argument("--md", help="append a Markdown section here (e.g. $GITHUB_STEP_SUMMARY)")
    p = sub.add_parser("pull", help="the earlier runs' trades-<run id> artifacts into OUT/<run id>/")
    p.add_argument("--out", required=True)
    p.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    p.add_argument("--workflow", default="wallets.yml")
    p.add_argument("--branch")
    p.add_argument("--api", default=os.environ.get("GITHUB_API_URL") or fetch_tapes.API)
    p.add_argument("--skip-run", help="a run id never pulled (default none: a re-run attempt pulls its first "
                                      "attempt's trades and goes on from them)")
    p.add_argument("--manifest")
    p.add_argument("--prefix", choices=PREFIXES, default="trades", help="the artifacts: trades-<run id> (default) or "
                                                                         "copystudy-<run id> (the earlier looks)")
    a = ap.parse_args(argv)
    for k in ("MEMEBOT_LIVE", "MEMEBOT_FEEDS", "MEMEBOT_REC"):    # never online as the bot, never a tape of its own
        os.environ[k] = "0"
    gha = os.environ.get("GITHUB_ACTIONS") == "true"
    if a.cmd == "pull":
        if not a.repo or not re.match(r"^[\w.-]+/[\w.-]+$", a.repo):
            ap.error("--repo OWNER/NAME (or $GITHUB_REPOSITORY) is needed (got %r)" % a.repo)
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if api is None and not token:
            ap.error("no token: set GH_TOKEN (in the workflow: ${{ github.token }} with permissions actions: read)")
        api = api or fetch_tapes.Api(token, a.api)
        try:
            man = pull(api, a.repo, a.out, a.workflow, a.branch, say=say,
                       skip_run=a.skip_run if a.skip_run and str(a.skip_run).isdigit() else None, prefix=a.prefix)
        except fetch_tapes.ApiError as e:
            say(("::warning::" if gha else "warning: ") + "the earlier trades could not be listed (%s): this run "
                "starts from none" % e)
            man = {"error": str(e)}
        if a.manifest:
            with open(a.manifest, "w", encoding="utf-8") as fh:
                json.dump(man, fh, indent=1)
        return 0
    window = _pos(ap, "window-s", a.window_s, float, 1.0)
    rpc = rpc or Rpc(a.rpc, max_calls=_pos(ap, "max-calls", a.max_calls, int, 1),
                     max_s=_pos(ap, "max-minutes", a.max_minutes, float, 0.1) * 60.0,
                     limiter=RateLimiter(_pos(ap, "per-ip", a.per_ip, int, 1), _pos(ap, "per-method", a.per_method,
                                                                                     int, 1),
                                         min_gap=_pos(ap, "min-gap-s", a.min_gap_s)),
                     timeout_s=_pos(ap, "timeout-s", a.timeout_s, float, 1.0))
    rep = fetch(a.tapes, a.out, window, _pos(ap, "max-coins", a.max_coins, int),
                _pos(ap, "seed", a.seed, int, -2 ** 62), _pos(ap, "max-minutes", a.max_minutes, float, 0.1),
                _pos(ap, "max-calls", a.max_calls, int, 1),
                _pos(ap, "probe", a.probe, int), rpc, a.tag, now=now, say=say,
                slack_s=_pos(ap, "slack-s", a.slack_s), max_tx=_pos(ap, "max-tx", a.max_tx, int, 1),
                max_pages=_pos(ap, "max-pages", a.max_pages, int, 1), encoding=a.encoding)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            json.dump(study.json_safe(rep), fh, indent=1)
    if a.md and rep.get("picked"):
        with open(a.md, "a", encoding="utf-8") as fh:
            fh.write(fetch_markdown(rep))
    if rep.get("stopped_kind") == "Blocked":
        say(("::error::" if gha else "error: ") + "the RPC node stopped the fetch: %s" % rep["stopped"])
    if rep.get("picked") and not (rep.get("rpc") or {}).get("ok"):
        say(("::error::" if gha else "error: ") + "not one RPC call succeeded")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
