#!/usr/bin/env python3
"""Meme Bot WALLETS: who bought and sold the bot's new pump.fun coins in their first minutes, read from Solana's
public RPC, for the copy-trading study (memebot/copystudy.py). Research on paper: no wallet, no money, no order.

    python3 memebot/wallets.py fetch --tapes DIR --out DIR [--window-s 600] [--max-coins 1200] [--seed 7]
                                     [--max-minutes 300] [--max-calls 100000] [--max-tx 200] [--probe K] [--tag NAME]
                                     [--rpc URL] [--encoding json|jsonParsed] [--md FILE] [--runs N]
    python3 memebot/wallets.py pull --out DIR [--repo OWNER/NAME] [--workflow wallets.yml] [--manifest FILE]
                                    [--prefix trades|copystudy]
    python3 memebot/wallets.py explain --sig SIGNATURE [--mint MINT]
    python3 memebot/wallets.py explain --curve CURVE --slot SLOT [--sig-prefix P] [--mint MINT] [--max-pages 10]
    python3 memebot/wallets.py explain --spec "sig=... | curve=... slot=... prefix=..."      (the workflow's input)
    python3 memebot/wallets.py chain --report wallets.json --runs N [--github-output FILE]   (the workflow's chain)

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
in --out (a summary line that is complete, or final: cut by the per-coin transaction cap alone; read under this run's
--max-tx, fits_cap; fetched with at least this run's --window-s and --slack-s: is_done) are skipped, so a run resumes
where an earlier one stopped, also across runs when their artifacts are unpacked into --out (the workflow's pull
step); a coin cut by the budget, the page cap, a missing or undecodable transaction or a history the node lacks is
fetched again from scratch next time (the study dedupes its trades), except a coin whose fetches read the whole window
(or up to the cap) but a hole: the same first hole twice, or holes three times (holes_final; a v2 transaction, a node
that never has one: a retry would stop there again), which is final and used up to its first hole. A coin whose
window is not over yet (created less than --window-s + 60 s ago) waits for a later run.

THE RPC (https://api.mainnet-beta.solana.com, public, GitHub Actions only; never from a developer's sandbox):
  getSignaturesForAddress(bonding curve, {limit 1000, before}) newest first, page by page, back past the coin's
  create (a blockTime older than the window, or the account's history ends: a page shorter than the limit, whose
  oldest signature that did not fail is the create itself: it must lie within CREATE_LATE_S of the tape's t0, else
  the node lacks the coin's start and the coin is an error, fetched again next run, never "complete"); a coin still
  busy an hour past its window is not paged back from now: getBlockTime / getBlock find a signature just after its
  window to page from (_jump; a coin is never dropped for what it did later); then getTransaction(sig, {encoding,
  maxSupportedTransactionVersion 1, commitment "confirmed"}) for each signature in [create - --slack-s, create +
  --window-s] that did not fail (the list's "err": failed ones are counted, never fetched), the oldest first.
  THE CAP (--max-tx, 200): the first 200 of them that did not fail, the window's oldest first, and the others of the
  200th's second (blockTime is whole seconds and the node's order inside a slot is its own: the study never gets half a
  second; at most 200 more, else that second is dropped whole: _fetch_txs), then "cap: 200 transactions", final for this
  cap (a run with another --max-tx reads the coin again, quiet or busy: by its run, never by its activity; a hole
  before the cap is final only through holes_final: is_done, fits_cap; every summary says its "max_tx") and
  covered_to the next second with a transaction. Why 200: the probe of run 46510588267 read 12 coins an hour; the 25
  coins' transactions that did not fail were heavy-tailed (1 to 24444; iMoney alone about 7 hours) and 80 % of them
  (3907 of 4859) had no trade of the mint; capped at 200 the same 25 cost 1593 getTransaction (sum of min(x, 200)),
  about 65 a coin instead of about 1100. A live copier can follow the same rule as
  the coin trades ("copy only buys among a coin's first 200 transactions"): outcome-blind, the same for every coin and
  both parts of the split. Its cost: a busy coin is cut after its first seconds; memebot/copystudy.py continues its
  curve past covered_to on the bot's own tape readings (summary: "cap" {n, t (the cap's second), rest (read past N to
  end it), whole, next_t, unread}).
  VERSIONS: Solana's v1 transaction format (SIMD-0385, live on mainnet since epoch 1035, 2026-09-15) carries most
  pump.fun trades now (76 % in the first probe); a node answers a transaction newer than the request's
  maxSupportedTransactionVersion with JSON-RPC -32015, so 1 is asked (--tx-version; legacy and v0 come back as
  before). A -32015 is never asked again in a loop: when it names a higher version, the run switches to it ONCE (the
  log says so, with the node's full message) and asks that signature again; any other -32015 is "undecodable"
  (a hole in the coin, never a guess). A null answer (the node did not find it) is asked again twice, after the
  coin's other transactions ("confirmed", then "finalized"); recovered and still missing are counted apart (one that
  comes back is read: no cut). A JSON-RPC error with a code is the node's answer for that signature (never asked
  again: "missing", its code counted), a transient one that outlasts the tries too; a call out of tries without a
  JSON-RPC answer (network errors, 5xx, 429) is asked again like a null.
  THE NODE'S LIMITS are in the headers of every answer it gives (run 46510588267: "x-ratelimit-method-limit: 10,
  x-ratelimit-method-remaining: -1, x-ratelimit-rps-limit: 250, x-ratelimit-conn-limit: 40, x-ratelimit-tier: free,
  retry-after: 10"; Solana's documentation spoke of 100 / 10 s per IP and 40 per method). Read from every answer
  that has them, a 200's too (rate_headers, RateLimiter.learn): a stated method limit L is met at L - 1 calls of that
  method in any 10 s (min with --per-method; never under 1; its ceiling too), a stated rps limit the same for all
  methods (the 250 is far above our 60: the method limit binds), a stated remaining <= 0 holds the next call of the
  method until our oldest call of it is 10 s old. The 10 s window is an ASSUMPTION (Solana's documented counting;
  the probe's own numbers agree: its 11 calls in 10 s were "remaining -1" of 10 and "239" of 250). The stated limits
  are said once when first heard and whenever they change, and in every "rpc ·" line. On the public node that is 9
  getTransaction in 10 s, about 1 call a second with no 429 (the probe: 0.70 calls a second, 100 x 429 in 2 h, each
  a 10 s Retry-After: 14 % of the run in backoff, 31 % waiting for the limiter). A node that states nothing is met
  as before. Always: one request at a time on one kept-alive HTTPS connection, at most --per-ip (60) and
  --per-method (36) calls in any 10 s, spread evenly (one call of a method every 10 s / its limit: no bursts) and
  --min-gap-s (0.1 s) between two; an HTTP 429 (or a JSON-RPC 429) waits its
  Retry-After (else 1, 2, 4 ... 60 s, with jitter) and lowers both limits by 30 % (once in 30 s at most unless they
  were raised since: a burst is one signal; never under 8 calls / 10 s) and remembers where it came (the ceiling);
  each 10 s without a 429 raises them a sixth of the configured ones again up to 85 % of the ceiling, then +1 a
  method every 30 s (a node whose limit is under ours is met there with a 429 every few minutes, never climbed over
  again and again), never past the configured ones; above the ceiling without a 429 it is forgotten (a passing burst
  costs about three minutes: RateLimiter); every answer of the node that is not a 429 counts as one that did not
  throttle, a JSON-RPC error too. --max-429 (12) in a row, or 60 in 5 minutes, stop the run (a node that keeps
  refusing is never hammered); 403 / 401 stop it at once (the node refuses this IP), as HTTP statuses and as JSON-RPC
  error codes; 5xx, time-outs (--timeout-s 30) and transient JSON-RPC errors (node behind, block not yet available)
  are tried again (--tries 6). A total budget of calls (--max-calls) and of wall time (--max-minutes) ends the run
  cleanly between two calls: the coin in progress gets a summary that says "budget" and how far it got. THE LOG: each
  429 (the headers, the body's start, our own calls in the 10 s before it, the limits before and after, the stated
  limit), the first answers of each JSON-RPC error code in full, the node's stated limits when first heard and when
  they change, and a "rpc ·" line every minute (calls a second, the latency mean / p50 / p90 / max of the answers
  that are not 429 and of the network errors, the limits now and lowest and the ceiling, what the node states and
  how much is left, the bytes in, the time on the wire / waiting for the limiter / in backoff, and whether one
  connection's latency (LATENCY-BOUND: a second connection would help) or the limiter binds: Rpc.bound).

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
  a fee claim, the migration); one with an event-shaped blob of the mint that does not parse (even beside others that
  do: its trade would be lost), or no meta at all, is "undecodable", and so is one whose event CPIs cannot be read
  (no innerInstructions, or pump.fun inner data that is not base58) while the mint's token balances moved (a trade
  can hide there: never "no_trade", never a guessed fallback). Every path is counted, per trade and per transaction,
  and printed; the probe shows them one by one.
  The answer's "version" (legacy, 0, 1) is counted; the account keys are the message's accountKeys (every key inline
  in legacy and v1; v0 appends meta.loadedAddresses' writable and readonly ones; jsonParsed lists them all). A shape
  the decoder does not know is "undecodable: <why>", never a guessed trade: another version, no account key, a v1 or
  legacy transaction with address lookups (no such thing in their formats), an event CPI of the mint whose program
  index is past the keys (and not in the log either). An undecodable transaction is a hole: like a missing one it
  cuts the coin (covered_to, not complete, fetched again next run). The probe prints the structure (keys, lengths,
  never the blobs) of the first two transactions of each version, and every run that of the first few not understood.
  THE DUMPS: a hole's own blobs (a TradeEvent of the mint that does not parse, an event CPI of the mint whose program
  is not resolved) are printed raw in every run, probe or not: the signature in full, the slot, the blob's length
  against EVENT_LEN, which check failed (event_check: too short, the is_buy byte, a reserve of 0) and its first 300
  bytes in hex, 20 a run at most (the probe's Gc8bCfM7EqgMQajB said "does not parse (2)" and nothing more).
  explain (--sig, or --curve --slot [--sig-prefix]: the signatures of the curve in that slot, paged back from a
  block just after it, never past it, --max-pages at most) reads one transaction again with the fetch's options and
  prints the decoder's verdict (for --mint, or every mint in it), the skeleton, every pump.fun instruction (top-level
  and inner) and every "Program data:" blob in hex with its TradeEvent check and its fields as read at the
  documented offsets, the log and the mint's token balances: a hole read without the transaction at hand.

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
      complete true when every transaction in it was read, else why ("budget: calls" / "budget: time" (a hole before
      it: "... (after missing N)"), "cap: N transactions" (final for a run with the same cap N: never fetched again;
      "cap: N transactions; missing M" when holes came before it: final only through holes_final's tries, as a
      "missing" one), "pages", "missing N", "undecodable N" (final after holes_final's tries), "blocked",
      "error: ...": all but the cap are fetched again by a later run) and covered_to: every trade before that
      blockTime is in the file (the study cuts the coin's window there); max_tx the cap N it was fetched under (the
      data's identity: a run or a study with another N reads it again or leaves it out, is_done / fits_cap);
      create_slot / create_t the account's
      first transaction when the history start was reached; besides (counts only, the study reads none of them):
      versions {legacy, 0, 1, ...}, undecodable {why: n}, nulls {asked_again, recovered, still_missing, not_asked},
      errors {JSON-RPC code: n}, flags {shape note: n}, tx_version (the maxSupportedTransactionVersion at the end),
      seconds (its wall time), hole (the first one: {sig, pos, kind} or null), decoder (DECODER_REV), chain [pairs
      of trades whose reserves chain, pairs checked] over the final lines.
--probe K: K coins only, every transaction shown on stdout (its path, the trader, the amounts, the reserves, whether
they chain with the trade before: the curve's real SOL before this trade + its SOL = after), a decoder report at the
end, and the first raw transactions of each kind in OUT/<tag>/probe_raw.jsonl: the first run checks the decoder on
the real chain before a big fetch. A probe's summaries say "probe": true: never done (the full run fetches those coins
again) and never in the study, so a decoder found wrong on the real chain leaves nothing behind.

chain: the workflow's chain (wallets.yml, input runs): from this run's report the next run's runs (chain_next): none
after the last run (runs 1; 12 at most), after a probe, after a fetch the node stopped (Blocked: 401 / 403, a 429
streak), when no watched coin is left or the coins done in the runs' trades that the study can still use (the
report's "done_total": created within the tapes' 14 days, TAPES_KEEP_H, less RUN_H for each of the chain's remaining
runs: the final study's tapes reach back that far at most and it leaves an older coin out, so the 30 days of trades
must not count one; "done_all" every done coin) reached max_coins ("target"); a report that cannot be read chains
anyway.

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
FINAL_WHY = ("cap",)                                  # over the transaction cap is done: a retry at the same cap would
                                                      # stop there too; but a hole before the cap ("cap: N
                                                      # transactions; missing M") is final only through holes_final,
                                                      # as any hole ("pages" is not: a coin busy AFTER its window must
                                                      # not be dropped for good by what it did later; fetch_coin)
JUMP_AFTER_S = 3600.0                                 # a first page this far past the window: jump (fetch_coin)
JUMP_PAD_S = 30.0                                     # the jump lands this long after the window's end
SLOT_S = 0.4                                          # a slot is about 400 ms (the jump's estimate only)
CREATE_LATE_S = 30.0                                  # the history's first transaction this long after the tape's t0:
                                                      # not the create (the node lacks the start: fetch_coin)
TRANSIENT = {-32005, -32004, -32603, -32014, -32016, -32429, 429}   # node behind, block not yet there, busy: again
REFUSED = {401, 403}                                  # a JSON-RPC error with this code (in an HTTP 200) is a refusal
                                                      # of this client, as the HTTP status is: the run stops
TX_VERSION = 1                                        # maxSupportedTransactionVersion: v1 (SIMD-0385), v0 and legacy
VERSION_NOT_SUPPORTED = -32015                        # "Transaction version (N) is not supported by the requesting
                                                      # client ... "maxSupportedTransactionVersion": N" (Agave)
KNOWN_VERSIONS = ("legacy", "0", "1", "none")         # the answer's "version" the decoder knows ("none": absent,
                                                      # an older node's legacy answer)
NULL_TRIES = 2                                        # a null getTransaction is asked again this often at most
NULL_COMMITMENTS = ("confirmed", "confirmed", "finalized")   # the first ask, then each ask again
SAY_ERRORS = 3                                        # the first answers of each JSON-RPC error code, in full
SAY_429 = 100                                         # 429 lines in the log at most (then every 50th)
TICK_S = 60.0                                         # an "rpc ·" line this often
MAX_429_WINDOW = (60, 300.0)                          # this many 429 within this many seconds stop the run too
SKELETONS = 2                                         # the probe's structure prints per transaction version
DECODER_REV = 2                                       # in each summary ("decoder"): a hole is final (below) only for
                                                      # the decoder that saw it; bump it when the decoder or the
                                                      # versions asked change, and the coins with holes are read again
HOLE_SAME = 2                                         # a coin whose fetches ended with the same first hole this often,
HOLE_MAX = 3                                          # or with any hole this often, is final (holes_final): its hole is
                                                      # the chain's or the node's, a retry would stop there again
LATENCY_BOUND = 0.9                                   # the pace line's verdict: one connection does less than this
                                                      # share of what the limiter allows now -> LATENCY-BOUND
# the node's own word on its limits, in the headers of every answer (run 46510588267's 429s: method-limit 10,
# method-remaining -1 after our 11th getTransaction in 10 s, rps-limit 250 with rps-remaining 239 = 250 - our 11,
# conn-limit 40, tier free, retry-after 10): the header -> the key rate_headers gives it
RATE_HEADERS = (("x-ratelimit-method-limit", "method_limit"), ("x-ratelimit-method-remaining", "method_remaining"),
                ("x-ratelimit-rps-limit", "rps_limit"), ("x-ratelimit-rps-remaining", "rps_remaining"),
                ("x-ratelimit-conn-limit", "conn_limit"), ("x-ratelimit-conn-remaining", "conn_remaining"),
                ("x-ratelimit-tier", "tier"))
HEADER_MARGIN = 1                                     # a stated limit L is met at L - 1 calls a window (our clock and
                                                      # the node's differ by the network's jitter)
SAY_LIMITS = 20                                       # "the node states its limits" lines a run at most
DUMPS = 20                                            # raw dumps of event blobs that do not parse, a run at most
HEX_BYTES = 300                                       # a dump shows this many bytes of a blob at most (hex)
EXPLAIN_BLOBS = 40                                    # explain: blobs shown at most (instructions, Program data)
EXPLAIN_LOGS = 120                                    # explain: log lines shown at most
EXPLAIN_PAGES = 10                                    # explain --curve --slot: signature pages at most
EXPLAIN_SIGS = 10                                     # explain --curve --slot: transactions explained at most
RUNS_CAP = 12                                         # the workflow's chain: runs at most (chain_next)
TAPES_KEEP_H = 336                                    # memebot.yml keeps its tapes 14 days: the study's tapes reach
                                                      # back this far at most (wallets.yml), so an older coin counts
                                                      # toward the chain's target never (fetch: done_total)
RUN_H = 6.0                                           # a chained run's hours at most (its 355-minute job and the
                                                      # downloads): the study comes this much later a run still to go
CAP_RE = re.compile(r"^cap: (\d+) transactions")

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
    "min_gap_s": 0.1,           # between two calls at least (and one method's calls window_s10 / its limit apart)
    "floor": 8,                 # a 429 never cuts a limit under this many calls in window_s10
    "tx_version": TX_VERSION,   # getTransaction's maxSupportedTransactionVersion
    "timeout_s": 30.0,
    "tries": 6,                 # one call: network errors, 5xx, 429, transient JSON-RPC errors
    "backoff_s": 1.0,           # 1, 2, 4 ... after a failure (without Retry-After)
    "max_backoff_s": 60.0,
    "max_429": 12,              # this many 429 in a row stop the run
    "max_tx": 200,              # transactions that did not fail read per coin at most, the oldest first, and the rest
                                # of the last one's second (a busier coin is cut there: "cap"; _fetch_txs)
    "max_pages": 100,           # signature pages per coin at most (100 000 signatures)
    "encoding": "json",
}


class Budget(Exception):
    """The run's budget is spent (calls or wall time): stop cleanly between two calls."""


class Blocked(Exception):
    """The node refuses us (403 / 401, or 429 after 429): stop the run, never hammer."""


class RpcError(Exception):
    """One request failed for good (a JSON-RPC error that is not transient, a bad answer, out of tries). code: the
    JSON-RPC error's code (None: no JSON-RPC answer, e.g. out of tries), message / data: the node's, in full."""

    def __init__(self, text, code=None, message=None, data=None):
        Exception.__init__(self, text)
        self.code, self.message, self.data = code, message, data


# ---------------------------------------------------------------- small helpers (garbage in never raises)

def _print(text):
    print(text, flush=True)                             # the job log's timestamps are the lines' own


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


def event_check(data):
    """Which of parse_trade_event's checks a blob fails -> text, or None when it parses (the two agree on every
    input: a test). The run's log printed "a TradeEvent of the mint that does not parse" and nothing more (run
    46510588267, Gc8bCfM7EqgMQajB): too short, is_buy not 0 / 1 or no reserves could not be told apart."""
    if not isinstance(data, (bytes, bytearray)):
        return "not bytes"
    data = bytes(data)
    if data[:8] != TRADE_DISC:
        return "not a TradeEvent (discriminator %s)" % data[:8].hex()
    if len(data) < EVENT_LEN:
        return "too short: %d bytes, EVENT_LEN %d" % (len(data), EVENT_LEN)
    if data[56] not in (0, 1):
        return "is_buy byte 0x%02x at offset 56 (not 0 or 1)" % data[56]
    vsol, vtok = struct.unpack_from("<QQ", data, 97)
    zero = [n for n, v in (("virtual SOL", vsol), ("virtual token", vtok)) if v <= 0]
    if zero:
        return "%s reserves 0 (offsets 97 / 105)" % " and ".join(zero)
    return None


def event_fields(data):
    """A TradeEvent-tagged blob's fields read at the documented offsets whatever the checks say, as far as the blob
    goes (explain: a layout that moved shows where): {"mint", "sol", "tok", "is_buy_byte", "user", "ts", "vsol",
    "vtok", "rsol", "rtok", "bytes_after"}."""
    data = bytes(data) if isinstance(data, (bytes, bytearray)) else b""
    f = {"length": len(data)}
    if len(data) >= 40:
        f["mint"] = b58encode(data[8:40])
    if len(data) >= 56:
        f["sol"], f["tok"] = struct.unpack_from("<QQ", data, 40)
    if len(data) >= 57:
        f["is_buy_byte"] = data[56]
    if len(data) >= 89:
        f["user"] = b58encode(data[57:89])
    if len(data) >= 97:
        f["ts"], = struct.unpack_from("<q", data, 89)
    if len(data) >= EVENT_LEN:
        f["vsol"], f["vtok"], f["rsol"], f["rtok"] = struct.unpack_from("<QQQQ", data, 97)
        f["bytes_after"] = len(data) - EVENT_LEN
    return f


def hexdump(raw, most=HEX_BYTES):
    """A blob's first `most` bytes as hex, and how many more there are."""
    raw = bytes(raw) if isinstance(raw, (bytes, bytearray)) else b""
    return raw[:most].hex() + (" ... (+%d bytes)" % (len(raw) - most) if len(raw) > most else "")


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


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _int_or(x, default):
    return x if _int(x) else default


def account_keys(tx):
    """Every account of a transaction in the order its instructions index them: the message's keys, then (json
    encoding, v0) the lookup tables' writable and readonly addresses. jsonParsed lists them all as {"pubkey"}. A v1
    (SIMD-0385) or legacy message has every key inline: its loadedAddresses are empty (shape_notes checks)."""
    msg = _dict(_dict(_dict(tx).get("transaction")).get("message"))
    keys = _list(msg.get("accountKeys"))
    parsed = any(isinstance(k, dict) for k in keys)
    out = [k if isinstance(k, str) else (_dict(k).get("pubkey") if isinstance(k, dict) else None) for k in keys]
    if not parsed:
        la = _dict(_dict(_dict(tx).get("meta")).get("loadedAddresses"))
        out += _list(la.get("writable")) + _list(la.get("readonly"))
    return [k if isinstance(k, str) else None for k in out]


def version_key(tx):
    """The answer's "version" as text: "legacy", "0", "1", ... ("none": absent; "odd": not a version)."""
    if not isinstance(tx, dict):
        return "odd"
    if "version" not in tx:
        return "none"
    v = tx.get("version")
    if v == "legacy":
        return "legacy"
    if _int(v) and 0 <= v <= 255:
        return str(v)
    return "odd"


def _indices(tx):
    """Every account index a transaction uses (the instructions' programIdIndex and accounts, the inner ones', the
    token balances' accountIndex): -> the largest, or -1."""
    msg = _dict(_dict(_dict(tx).get("transaction")).get("message"))
    meta = _dict(_dict(tx).get("meta"))
    top = -1
    ins = [i for i in _list(msg.get("instructions")) if isinstance(i, dict)]
    for g in _list(meta.get("innerInstructions")):
        ins += [i for i in _list(_dict(g).get("instructions")) if isinstance(i, dict)]
    for i in ins:
        for x in [i.get("programIdIndex")] + _list(i.get("accounts")):
            if _int(x):
                top = max(top, x)
    for b in _list(meta.get("preTokenBalances")) + _list(meta.get("postTokenBalances")):
        x = _dict(b).get("accountIndex")
        if _int(x):
            top = max(top, x)
    return top


def shape_notes(tx, keys, version):
    """What in a transaction's shape the decoder does not expect -> ([notes it cannot decode past], [notes only
    counted]). A v1 (SIMD-0385) or legacy message has no address lookup tables: lookups there are a format the
    decoder does not know (its keys could be wrong: never a guessed trade). An index past the keys, no inner
    instructions, balances that do not match the keys are counted (and decide where they matter: _decode,
    fallback_trades)."""
    msg = _dict(_dict(_dict(tx).get("transaction")).get("message"))
    meta = _dict(_dict(tx).get("meta"))
    stop, notes = [], []
    lookups = _list(msg.get("addressTableLookups"))
    la = _dict(meta.get("loadedAddresses"))
    loaded = len(_list(la.get("writable"))) + len(_list(la.get("readonly")))
    if version in ("1", "legacy") and (lookups or loaded):
        stop.append("a %s transaction with address lookups (%d tables, %d loaded addresses): not in its format" % (
            "v1" if version == "1" else "legacy", len(lookups), loaded))
    elif version == "1" and "addressTableLookups" in msg:
        notes.append("v1 with an empty addressTableLookups")           # not in Agave's v1 encoding: worth a look
    top = _indices(tx)
    if top >= len(keys):
        notes.append("index past the keys")
    if not isinstance(meta.get("innerInstructions"), list):
        notes.append("no innerInstructions")
    if len(_list(meta.get("preBalances"))) != len(keys) or len(_list(meta.get("postBalances"))) != len(keys):
        notes.append("balances do not match the keys")
    return stop, notes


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


def _program(ins, keys):
    """An instruction's program: its programId (jsonParsed), else the key at its programIdIndex, else None."""
    pid = ins.get("programId")
    if not isinstance(pid, str):
        i = ins.get("programIdIndex")
        pid = keys[i] if _int(i) and 0 <= i < len(keys) else None
    return pid


def _cpi_events(tx, keys, tags=None, unresolved=None, unreadable=None):
    """The event-CPI blobs (tag stripped) of inner instructions to the pump.fun program, in execution order, and how
    many tagged ones other programs got (never believed); tags: a Counter of the tag's byte order seen (le / sha);
    unresolved: a list that gets the tagged blobs whose program index is past the keys (whose program is not known:
    never believed, and a hole when they are the mint's: _decode); unreadable: a list that gets each inner instruction
    of the pump.fun program (or of a program not resolved) whose data is not base58 text (an encoding the decoder does
    not read: its events cannot be seen, _decode)."""
    out, foreign = [], 0
    groups = [g for g in _list(_dict(_dict(tx).get("meta")).get("innerInstructions")) if isinstance(g, dict)]
    groups.sort(key=lambda g: num(g.get("index")) if num(g.get("index")) is not None else 1e18)
    for g in groups:
        for ins in _list(g.get("instructions")):
            if not isinstance(ins, dict):
                continue
            data = b58decode(ins.get("data")) if isinstance(ins.get("data"), str) else None
            if data is None:
                if unreadable is not None and _program(ins, keys) in (PUMP_PROGRAM, None) and "parsed" not in ins:
                    unreadable.append(type(ins.get("data")).__name__)
                continue
            if data[:8] not in EVENT_CPI_TAGS or data[8:16] != TRADE_DISC:
                continue
            pid = _program(ins, keys)
            if pid == PUMP_PROGRAM:
                out.append(data[8:])
                if tags is not None:
                    tags[EVENT_CPI_TAGS[data[:8]]] += 1
            elif pid is None:
                if unresolved is not None:
                    unresolved.append(data[8:])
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
    if curve and curve in keys and len(pre) == len(keys) == len(post):     # else its index says nothing: the signer's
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
    "truncated", "version", "notes"}. kind: "trade" (one or more trades of the mint), "no_trade" (it succeeded and
    traded nothing of it), "failed" (meta.err), "undecodable" (why: no meta, an event of the mint that does not parse,
    a shape the decoder does not know: another version, no account key, address lookups where the format has none, an
    event CPI of the mint whose program is not resolved), "missing" (None: the node did not have it). trades in the
    order the program emitted them (each with its path); version: version_key; notes: the shape notes only counted
    (shape_notes). Never raises."""
    out = {"kind": "undecodable", "trades": [], "why": None, "slot": None, "t": None, "foreign": 0, "other_mint": 0,
           "dupes": 0, "truncated": False, "tags": collections.Counter(), "version": version_key(tx), "notes": [],
           "bad": []}
    try:
        return _decode(tx, mint, curve, out)
    except Exception as e:                              # noqa: BLE001 - garbage from the network never raises
        out.update(kind="undecodable", trades=[], why="decoder error: %s" % type(e).__name__)
        return out


def _decode(tx, mint, curve, out):
    if tx is None:
        out.update(kind="missing", why="no transaction (null)", version="-")
        return out
    if not isinstance(tx, dict):
        out["why"] = "not a transaction"
        return out
    slot = tx.get("slot")
    out["slot"] = slot if isinstance(slot, int) and not isinstance(slot, bool) and slot >= 0 else None
    bt = num(tx.get("blockTime"))
    out["t"] = bt
    if out["version"] not in KNOWN_VERSIONS:
        out["why"] = "transaction version %s (unknown to the decoder)" % (
            out["version"] if out["version"] != "odd" else repr(tx.get("version"))[:20])
        return out
    meta = tx.get("meta")
    if not isinstance(meta, dict):
        out["why"] = "no meta"
        return out
    if meta.get("err") is not None:
        out.update(kind="failed", why="failed: %s" % json.dumps(meta.get("err"))[:80])
        return out
    keys = account_keys(tx)
    if not any(isinstance(k, str) for k in keys):
        out["why"] = "no account keys"
        return out
    stop, out["notes"] = shape_notes(tx, keys, out["version"])
    if stop:
        out["why"] = stop[0]
        return out
    unresolved, unreadable = [], []
    cpi, f1 = _cpi_events(tx, keys, out["tags"], unresolved, unreadable)
    logs, f2, out["truncated"] = _log_events(meta.get("logMessages"))
    out["foreign"] = f1 + f2
    events, bad = [], []                                # bad: (path, bytes) of the mint's blobs that do not parse
    seen = collections.Counter()
    for raw in cpi:
        ev = parse_trade_event(raw)
        if ev is None:
            if _mint_of(raw) == mint:
                bad.append(("event_cpi", raw))
            continue
        if ev["mint"] != mint:
            out["other_mint"] += 1
            continue
        seen[ev["core"]] += 1
        events.append(_trade_of(ev, "event_cpi"))
    in_log = collections.Counter()
    for raw in logs:
        ev = parse_trade_event(raw)
        if ev is None:
            if _mint_of(raw) == mint:
                bad.append(("event_log", raw))
            continue
        if ev["mint"] != mint:
            out["other_mint"] += 1
            continue
        in_log[ev["core"]] += 1
        if seen[ev["core"]] > 0:                         # the same event both ways: one trade
            seen[ev["core"]] -= 1
            out["dupes"] += 1
            continue
        events.append(_trade_of(ev, "event_log"))
    lost = []
    for raw in unresolved:                              # an event CPI whose program index is past the keys: its
        ev = parse_trade_event(raw)                     # program is not known; the mint's is a hole unless the log
        if ev is None:                                  # (the program's own lines) has the same event
            if _mint_of(raw) == mint:
                lost.append(("unresolved", raw))
            continue
        if ev["mint"] != mint:
            continue
        if in_log[ev["core"]] > 0:
            in_log[ev["core"]] -= 1
            continue
        lost.append(("unresolved", raw))
    # the blobs of a hole are kept ("bad": (path, bytes)): the fetch dumps them into the log (_dump_bad), the bytes
    # and which check failed (event_check), so a hole can be read without the transaction
    if lost:
        out.update(kind="undecodable", trades=[], bad=lost,
                   why="an event CPI of the mint whose program is not resolved (%d, an index past the %d keys)" % (
                       len(lost), len(keys)))
        return out
    if bad:                                             # one of the mint's events not read: the trades are not all
        out.update(kind="undecodable", trades=[], bad=bad,
                   why="a TradeEvent of the mint that does not parse (%d%s)" % (
                       len(bad), ", besides %d that do" % len(events) if events else ""))
        return out
    # the event CPIs cannot be read (pump.fun emits its events that way only now): inner instructions absent, or the
    # program's data not base58. When the mint's tokens moved, a trade can hide there: a hole, never "no_trade" (a
    # trader that is not the fee payer) nor a guessed fallback (one that is)
    blind = ("%d pump.fun inner instructions whose data is not base58 (%s)" % (
        len(unreadable), "/".join(sorted(set(unreadable)))) if unreadable else
        "no innerInstructions" if not isinstance(meta.get("innerInstructions"), list) and not events else None)
    if blind and _mint_moved(meta, mint):
        out.update(kind="undecodable", trades=[], why="the event CPIs cannot be read: %s, and the mint's token "
                                                      "balances moved" % blind)
        return out
    if events:
        out.update(kind="trade", trades=events)
        return out
    t, why = fallback_trades(tx, mint, curve, keys)
    if t is not None:
        out.update(kind="trade", trades=[t], why="fallback: no event of the mint decoded")
        return out
    out.update(kind="no_trade", why=why)
    return out


def _mint_moved(meta, mint):
    """Did any account's balance of the mint change (pre / postTokenBalances; True when they are not lists: not
    known)?"""
    pre, post = meta.get("preTokenBalances"), meta.get("postTokenBalances")
    if not isinstance(pre, list) or not isinstance(post, list):
        return True
    amounts = []
    for entries in (pre, post):
        got = collections.defaultdict(int)
        for b in entries:
            if isinstance(b, dict) and b.get("mint") == mint:
                where = b.get("accountIndex") if _int(b.get("accountIndex")) else str(b.get("owner"))
                got[where] += _amount(b) or 0
        amounts.append(got)
    return any(amounts[0].get(k, 0) != amounts[1].get(k, 0) for k in set(amounts[0]) | set(amounts[1]))


def _mint_of(raw):
    """The mint field of an event-shaped blob too short or odd to parse, or None."""
    if isinstance(raw, (bytes, bytearray)) and len(raw) >= 40 and bytes(raw[:8]) == TRADE_DISC:
        return b58encode(raw[8:40])
    return None


def _shape(x, values=False, brief=False):
    """A value's shape in a few characters: a dict's keys (with their small values when `values`; their number when
    `brief`), a list's length and what it holds, a string's kind (never its text: no base58 or base64 blob in the
    log)."""
    if brief and isinstance(x, dict):
        return "{%d keys}" % len(x)
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "bool"
    if isinstance(x, (int, float)):
        return ("%s" % x) if values else type(x).__name__
    if isinstance(x, str):
        return "str"
    if isinstance(x, dict):
        if values:
            return "{%s}" % ",".join("%s:%s" % (k, _shape(v, True) if not isinstance(v, (dict, list)) else _shape(v))
                                     for k, v in sorted(x.items(), key=lambda kv: str(kv[0])))
        return "{%s}" % ",".join(sorted(str(k) for k in x))
    if isinstance(x, list):
        kinds = sorted(set(type(v).__name__ for v in x))
        return "[%d%s]" % (len(x), (" " + "/".join(kinds)) if kinds else "")
    return type(x).__name__


def skeleton(tx, d=None):
    """A getTransaction answer's structure for the log, never its blobs: the version, the top-level, transaction,
    message and meta keys with each value's shape (lengths, the header and transactionConfig with their numbers), the
    lengths of accountKeys / loadedAddresses / innerInstructions, the largest account index against the keys, the
    heads (16 bytes, hex) of the pump.fun program's inner instructions, and (d) what the decoder made of it."""
    if not isinstance(tx, dict):
        return "skeleton · not a transaction: %s" % _shape(tx)
    t = _dict(tx.get("transaction"))
    msg = _dict(t.get("message"))
    meta = _dict(tx.get("meta"))
    keys = account_keys(tx)
    la = meta.get("loadedAddresses")
    inner = _list(meta.get("innerInstructions"))
    n_inner = sum(len(_list(_dict(g).get("instructions"))) for g in inner)
    heads = collections.Counter()
    for g in inner:
        for ins in _list(_dict(g).get("instructions")):
            ins = _dict(ins)
            pid = ins.get("programId")
            if not isinstance(pid, str):
                i = ins.get("programIdIndex")
                pid = keys[i] if _int(i) and 0 <= i < len(keys) else None
            if pid == PUMP_PROGRAM:
                raw = b58decode(ins.get("data")) if isinstance(ins.get("data"), str) else None
                heads[raw[:8].hex() + "+" + raw[8:16].hex() if raw else "?"] += 1
    parts = ["skeleton · version %s" % (json.dumps(tx.get("version")) if "version" in tx else "absent"),
             "top {%s}" % ", ".join("%s %s" % (k, _shape(tx[k], brief=True)) for k in sorted(tx)),
             "transaction {%s}" % ", ".join("%s %s" % (k, _shape(t[k], brief=True)) for k in sorted(t)),
             "message {%s}" % ", ".join("%s %s" % (k, _shape(msg[k], k in ("header", "transactionConfig")))
                                        for k in sorted(msg)),
             "meta {%s}" % ", ".join("%s %s" % (k, _shape(meta[k])) for k in sorted(meta)),
             "accountKeys %d (%s) · loadedAddresses %s · innerInstructions %d groups, %d instructions" % (
                 len(_list(msg.get("accountKeys"))), _shape(_list(msg.get("accountKeys"))[:1]),
                 "absent" if la is None else "writable %d readonly %d" % (len(_list(_dict(la).get("writable"))),
                                                                          len(_list(_dict(la).get("readonly")))),
                 len(inner), n_inner),
             "largest account index %d of %d keys" % (_indices(tx), len(keys)),
             "pump.fun inner heads %s" % (", ".join("%s x%d" % kv for kv in sorted(heads.items())) or "none")]
    if d is not None:
        parts.append("decoded %s%s, %d trades%s" % (d.get("kind"), (" (%s)" % d["why"]) if d.get("why") else "",
                                                    len(d.get("trades") or []),
                                                    (" · notes: " + "; ".join(d["notes"])) if d.get("notes") else ""))
    return " · ".join(parts)[:3000]


# ---------------------------------------------------------------- the RPC client

class RateLimiter(object):
    """Sliding windows over a clock: at most per_ip calls in any `window` seconds, at most per_method of one method,
    min_gap seconds between two calls and (even) the calls spread evenly: one of a method every window / per_method
    seconds, one of any every window / per_ip (36 calls in 10 s are one every 0.28 s, never a burst of 36 in 3.6 s
    and then a wait). wait() sleeps until a call may go and books it.
    Additive increase, multiplicative decrease with a remembered ceiling (TCP's slow start and congestion avoidance):
    slow() (every 429) cuts both limits by 30 %, never under `floor`, at most once in `cut_window` seconds unless the
    limits were raised since the last cut (a burst of 429 answers is one signal: nine in a row are one overload, not
    nine; a 429 after a raise is a new one), and remembers the limits it cut from as the ceiling (about where the node
    throttles). ok() (every answer of the node that is not a 429: it did not throttle) raises them: fast (a sixth of
    the configured limits once `quiet` seconds passed since the last 429 and the last raise) while they are under
    `near` (85 %) of the ceiling, or no ceiling is known; from there slowly (+1 a method, about the same share a host,
    once `probe_s` seconds passed: congestion avoidance), never past the configured ones; once the limits are above
    the ceiling without a 429 the ceiling was a passing one and is forgotten (fast again). A node whose limit is under
    the configured one is then met at its limit with a 429 every few minutes (the fast rise alone climbed straight
    back over it every cycle: about 7 a minute, and its "60 in 300 s" stop ended the run); a passing burst costs
    about three minutes. (The first probe's limiter counted only real results and raised one step a 100 of them: 80 %
    of the answers were JSON-RPC errors, and five cuts in its first minute left it at 4 calls in 10 s for 38
    minutes.)
    THE NODE'S WORD (learn, from the x-ratelimit-* headers of every answer that has them, a 200 as well as a 429:
    rate_headers): the probe of run 46510588267 found its limit by 429s (36 configured, a ceiling of 11 learned, 100
    x 429 in 2 h, each a 10 s Retry-After: 14 % of the run in backoff) although every answer said it: "method-limit
    10, method-remaining -1". A stated method limit L makes that method's limit min(configured, the slow-start /
    congestion-avoidance one above, L - margin, never under 1) per window, and its ceiling (it never climbs past
    it: limit_for); a stated rps limit the same for all methods together (ip_limit; the public node's 250 is far
    above our 60: the method limit binds). The window is `window` (10 s): ASSUMED, it is Solana's documented
    counting, and the probe's own numbers agree (its 11 calls in 10 s were "remaining -1" of 10 and "remaining 239"
    of 250). The margin of 1 absorbs the jitter between our clock and the node's (latency varies: two calls 1.1 s
    apart here can arrive 0.9 s apart there). A stated remaining <= 0 (the node counts its window full: the jitter,
    or another client behind the same IP) holds the next call of that method (rps: of any) until OUR oldest call of
    it in the window is `window` old: the node's window has then let one of ours go. Spread evenly, 9 calls in 10 s
    are one every 1.1 s: about 0.9 getTransaction a second with no 429 on the public node. A node that states
    nothing is met exactly as before (the cuts, the raises, the ceiling: limit_for is per_method then); the 429
    backoff, the streak stop and the 401 / 403 stop (Rpc) are the same for both."""

    def __init__(self, per_ip=60, per_method=36, window=10.0, min_gap=0.1, clock=time.monotonic, sleep=time.sleep,
                 floor=8, even=True, cut_window=30.0, quiet=None, steps=6, near=0.85, probe_s=30.0,
                 margin=HEADER_MARGIN):
        self.per_ip, self.per_method, self.window, self.min_gap = int(per_ip), int(per_method), float(window), \
            float(min_gap)
        self.max_ip, self.max_method = self.per_ip, self.per_method
        self.clock, self.sleep = clock, sleep
        self.floor_ip = max(1, min(int(floor), self.max_ip // 2))        # tiny configured limits: half of them
        self.floor_method = max(1, min(int(floor), self.max_method // 2))
        self.even, self.cut_window = bool(even), float(cut_window)
        self.quiet = self.window if quiet is None else float(quiet)
        self.step_ip, self.step_method = max(1, self.max_ip // int(steps)), max(1, self.max_method // int(steps))
        self.near, self.probe_s = float(near), float(probe_s)
        self.slow_ip = max(1, int(round(self.max_ip / float(max(1, self.max_method)))))   # +1 a method: this a host
        self.ceil_ip = self.ceil_method = None  # the limits the last cut came from (None: no ceiling known)
        self.mode = "fast"                      # the last raise's: "fast" / "slow" (congestion avoidance)
        self.all = collections.deque()
        self.by = collections.defaultdict(collections.deque)
        self.last_by = {}
        self.waited = 0.0
        self.slowed = 0
        self.raised = 0
        self.n429 = 0
        self.oks = 0
        self.last = None
        self.last_slow = None                   # the last cut
        self.last_429 = None                    # the last 429 (cut or not)
        self.last_raise = None
        self.low_ip, self.low_method = self.per_ip, self.per_method
        self.margin = max(0, int(margin))
        self.stated = {}                        # method -> the node's stated limit (calls a window: method-limit)
        self.stated_ip = None                   # the node's stated limit of all methods together (rps-limit)
        self.conn_limit, self.tier = None, None  # the log's only
        self.heard = {}                         # method -> the node's last readable headers (rate_headers)
        self.hold_by = {}                       # method -> no call of it before this time (it said 0 left)
        self.hold_all = None                    # no call at all before this time (rps: 0 left)
        self.holds = 0                          # remaining <= 0 answers (each one a hold)
        self.held = 0.0                         # seconds of waiting the holds added past our own rules (in `waited`)

    def _trim(self, now):
        for q in [self.all] + list(self.by.values()):
            while q and q[0] <= now - self.window:
                q.popleft()

    def recent(self, method, now=None):
        """(calls of `method`, calls in all) in the last window: the 429 lines say how fast we were."""
        now = self.clock() if now is None else now
        self._trim(now)
        return len(self.by[method]), len(self.all)

    def cap_for(self, method):
        """A method's ceiling: the configured limit, or less when the node states its own (L - margin, at least 1)."""
        L = self.stated.get(method)
        return self.max_method if L is None else max(1, min(self.max_method, L - self.margin))

    def limit_for(self, method):
        """Calls of `method` in any window now: the slow-start / congestion-avoidance limit (per_method), never past
        what the node states for it (cap_for). A node that states nothing: per_method, as before."""
        return max(1, min(self.per_method, self.cap_for(method)))

    def ip_limit(self):
        """Calls of all methods in any window now: per_ip, never past the node's stated rps limit less the margin."""
        if self.stated_ip is None:
            return self.per_ip
        return max(1, min(self.per_ip, self.stated_ip - self.margin))

    def _hold(self, method, now):
        h = self.hold_by.get(method)
        h = h if h is not None and h > now else None
        a = self.hold_all if self.hold_all is not None and self.hold_all > now else None
        return max([x for x in (h, a) if x is not None] or [now])

    def delay(self, method, now, holds=True):
        """Seconds until a call of `method` may go at `now` (0: now); holds False: as if the node had never said "0
        left" (what the holds add: `held`)."""
        self._trim(now)
        d = 0.0
        lim_ip, lim_m = self.ip_limit(), self.limit_for(method)
        if len(self.all) >= lim_ip:
            d = max(d, self.all[len(self.all) - lim_ip] + self.window - now)
        q = self.by[method]
        if len(q) >= lim_m:
            d = max(d, q[len(q) - lim_m] + self.window - now)
        if self.last is not None:
            d = max(d, self.last + max(self.min_gap, self.window / lim_ip if self.even else 0.0) - now)
        if self.even and self.last_by.get(method) is not None:
            d = max(d, self.last_by[method] + self.window / lim_m - now)
        if holds:
            d = max(d, self._hold(method, now) - now)
        return max(0.0, d)

    def wait(self, method, deadline=None):
        while True:
            now = self.clock()
            d = self.delay(method, now)
            if d <= 1e-9:
                self.all.append(now)
                self.by[method].append(now)
                self.last = self.last_by[method] = now
                return
            if deadline is not None and now + d > deadline:
                raise Budget("time")
            free = self.delay(method, now, holds=False)
            self.sleep(d)
            self.waited += d
            self.held += max(0.0, d - free)             # what the node's "0 left" added to our own spacing

    def learn(self, method, h, now=None):
        """The node's word on its limits (rate_headers of one answer to `method`) -> what in its stated limits (of a
        method, of all methods, the connections, the tier) is new or changed, as texts ([]: nothing): the log says so
        (Rpc). A remaining <= 0 holds the next call of that method (rps: of any) until our own oldest call of it in
        the window is a window old (none: a window from now)."""
        if not h:
            return []
        now = self.clock() if now is None else now
        self._trim(now)
        self.heard[method] = dict(h)
        changes = []
        for key, old, name in (("method_limit", self.stated.get(method), method), ("rps_limit", self.stated_ip,
                                                                                    "all methods"),
                               ("conn_limit", self.conn_limit, "connections"), ("tier", self.tier, "tier")):
            v = h.get(key)
            if v is None or v == old:
                continue
            changes.append("%s %s first heard" % (name, v) if old is None else "%s %s -> %s" % (name, old, v))
            if key == "method_limit":
                self.stated[method] = int(v)
            elif key == "rps_limit":
                self.stated_ip = int(v)
            elif key == "conn_limit":
                self.conn_limit = int(v)
            else:
                self.tier = v
        r = h.get("method_remaining")
        if r is not None and r <= 0:
            q = self.by[method]
            until = (q[0] if q else now) + self.window
            self.hold_by[method] = max(self.hold_by.get(method) or until, until)
            self.holds += 1
        r = h.get("rps_remaining")
        if r is not None and r <= 0:
            until = (self.all[0] if self.all else now) + self.window
            self.hold_all = max(self.hold_all or until, until)
            self.holds += 1
        return changes

    def stated_text(self, remaining=True):
        """What the node states, and what we make of it, in one line ("" when it states nothing)."""
        if not (self.stated or self.stated_ip is not None or self.conn_limit is not None or self.tier is not None):
            return ""
        parts = []
        for m in sorted(self.stated):
            r = self.heard.get(m, {}).get("method_remaining") if remaining else None
            parts.append("%s %d a window%s -> ours at most %d (now %d)" % (
                m, self.stated[m], " (%d left)" % r if r is not None else "", self.cap_for(m), self.limit_for(m)))
        if self.stated_ip is not None:
            last = [x.get("rps_remaining") for x in self.heard.values() if x.get("rps_remaining") is not None]
            parts.append("all methods %d a window%s -> ours %d" % (
                self.stated_ip, " (%d left)" % last[-1] if last and remaining else "", self.ip_limit()))
        if self.conn_limit is not None:
            parts.append("%d connections (we use 1)" % self.conn_limit)
        if self.tier is not None:
            parts.append("tier %s" % self.tier)
        if self.holds:
            parts.append("%d answers said 0 left (held %.0f s)" % (self.holds, self.held))
        return "; ".join(parts) + " (a window of %g s: assumed, Solana's documented counting)" % self.window

    def slow(self):
        """A 429: both limits cut by 30 % (never under the floor), at most once in cut_window unless they were raised
        since the last cut (a burst is one signal, a 429 after a raise a new one); the limits cut from are the
        ceiling; every 429 restarts the quiet time before a raise. -> True when it cut."""
        now = self.clock()
        self.n429 += 1
        self.last_429 = now
        raised_since = self.last_raise is not None and (self.last_slow is None or self.last_raise > self.last_slow)
        if self.last_slow is not None and now - self.last_slow < self.cut_window and not raised_since:
            return False
        self.last_slow = now
        self.ceil_ip, self.ceil_method = self.per_ip, self.per_method
        self.per_ip = max(self.floor_ip, int(self.per_ip * 0.7))
        self.per_method = max(self.floor_method, int(self.per_method * 0.7))
        self.low_ip, self.low_method = min(self.low_ip, self.per_ip), min(self.low_method, self.per_method)
        self.slowed += 1
        return True

    def ok(self):
        """An answer that is not a 429: the limits go up, never past the configured ones: a step (a sixth of them)
        once `quiet` seconds passed since the last 429 and the last raise while they are under `near` of the ceiling
        (or none is known), never past that mark; from it +1 a method once `probe_s` seconds passed; above the
        ceiling (no 429 there) the ceiling is forgotten. -> True when it raised."""
        self.oks += 1
        if self.per_ip >= self.max_ip and self.per_method >= self.max_method:
            return False
        now = self.clock()
        if self.ceil_method is not None and self.per_method > self.ceil_method:
            self.ceil_ip = self.ceil_method = None      # past where the node throttled, and no 429: it was passing
        mark_m = int(self.near * self.ceil_method) if self.ceil_method is not None else None
        fast = mark_m is None or self.per_method < mark_m
        refs = [x for x in (self.last_429, self.last_raise) if x is not None]
        if refs and now - max(refs) < (self.quiet if fast else self.probe_s):
            return False
        if fast:
            ip, m = self.per_ip + self.step_ip, self.per_method + self.step_method
            if mark_m is not None:                      # fast up to the mark only, then slowly
                m = min(m, mark_m)
                ip = min(ip, max(self.per_ip, int(self.near * self.ceil_ip)))
        else:
            ip, m = self.per_ip + self.slow_ip, self.per_method + 1
        self.per_ip, self.per_method = min(self.max_ip, ip), min(self.max_method, m)
        self.mode = "fast" if fast else "slow"
        self.last_raise = now
        self.raised += 1
        return True

    def limits(self):
        return {"per_ip": self.per_ip, "per_method": self.per_method, "lowest_per_ip": self.low_ip,
                "lowest_per_method": self.low_method, "max_per_ip": self.max_ip, "max_per_method": self.max_method,
                "cuts": self.slowed, "raises": self.raised, "429": self.n429, "waited_s": round(self.waited, 1),
                "ceiling": [self.ceil_method, self.ceil_ip] if self.ceil_method is not None else None,
                "stated": dict(self.stated), "stated_ip": self.stated_ip, "conn_limit": self.conn_limit,
                "tier": self.tier, "effective": {m: self.limit_for(m) for m in sorted(set(self.stated) | set(self.by))},
                "ip_limit": self.ip_limit(), "holds": self.holds, "held_s": round(self.held, 1)}


def retry_after(headers):
    """An HTTP Retry-After in seconds (0 to 600), or None (absent, an HTTP date, garbage)."""
    v = num(_dict(headers).get("retry-after"))
    return v if v is not None and 0 <= v <= 600 else None


INT_RE = re.compile(r"^-?\d{1,9}$")


def rate_headers(headers):
    """The node's x-ratelimit-* headers (RATE_HEADERS) -> {"method_limit", "method_remaining", "rps_limit",
    "rps_remaining", "conn_limit", "conn_remaining", "tier"}: the ones present and readable only ({} when none). A
    limit is an integer >= 1 ("unlimited", garbage and 0 are left out: never a limit of 0), a remaining any integer
    (-1: one over), the tier short text. Header names in any case."""
    hd = {str(k).lower(): v for k, v in _dict(headers).items()}
    out = {}
    for name, k in RATE_HEADERS:
        v = hd.get(name)
        if v is None:
            continue
        if k == "tier":
            t = str(v).strip()[:20]
            if t:
                out[k] = t
            continue
        t = str(v).strip()
        if not INT_RE.match(t):
            continue
        n = int(t)
        if k.endswith("_limit") and n < 1:
            continue
        out[k] = n
    return out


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
    fake clock in the tests (the limiter and the deadline share it). say(text): the log (fetch sets it): each 429, the
    first SAY_ERRORS answers of each JSON-RPC error code in full, an "rpc ·" line every TICK_S. tx_version:
    getTransaction's maxSupportedTransactionVersion (switched at most once a run: _fetch_txs, on a -32015 naming a
    higher one). Latency: the transport's time per call (the last 500 of each method), bytes: the answers' sizes.
    Every HTTP answer's x-ratelimit-* headers (a 200's too, a 429's, a 5xx's) go to the limiter (RateLimiter.learn):
    the stated limits are said once when first heard and whenever they change (SAY_LIMITS lines at most), and in
    every "rpc ·" line."""

    def __init__(self, url=PUBLIC_RPC, transport=None, limiter=None, max_calls=None, max_s=None,
                 clock=time.monotonic, sleep=time.sleep, tries=6, backoff_s=1.0, max_backoff_s=60.0, max_429=12,
                 timeout_s=30.0, seed=7, tx_version=TX_VERSION, say=None, tick_s=TICK_S,
                 max_429_window=MAX_429_WINDOW):
        self.url = url
        self.transport = transport or HttpTransport(url, timeout_s)
        self.clock, self.sleep = clock, sleep
        self.limiter = limiter or RateLimiter(clock=clock, sleep=sleep)
        self.max_calls = int(max_calls) if max_calls else None
        self.t_start = clock()
        self.deadline = self.t_start + float(max_s) if max_s else None
        self.tries, self.backoff_s, self.max_backoff_s = max(1, int(tries)), float(backoff_s), float(max_backoff_s)
        self.max_429 = max(1, int(max_429))
        self.max_429_window = max_429_window
        self.rng = random.Random(seed)
        self.calls = 0
        self.by_method = collections.Counter()
        self.http = collections.Counter()               # status codes, "network", "json", "rpc <code>"
        self.retries = 0
        self.backoff_total = 0.0
        self.streak_429 = 0
        self.recent_429 = collections.deque()
        self.ok = 0
        self.ids = 0
        self.tx_version = int(tx_version)
        self.version_switch = None                      # (from, to, the node's message) once it switched
        self.say = say
        self.tick_s = float(tick_s)
        self.last_tick = (self.t_start, 0)
        self.lat = collections.defaultdict(lambda: collections.deque(maxlen=500))
        self.lat_n = collections.Counter()
        self.wire_s = 0.0                               # the transport's time in all (every call: 429s and errors too)
        self.bytes_in = 0
        self.errors = collections.Counter()             # JSON-RPC error codes
        self.error_text = {}                            # code -> the first full message
        self.log_429 = []                               # the first 429s, for the report
        self.heard = 0                                  # answers with x-ratelimit-* headers
        self.limit_lines = 0                            # "the node states its limits" lines said
        self.limit_changes = 0                          # times the stated limits changed (the first hearing too)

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

    def _say(self, text):
        if self.say is not None:
            self.say(text)

    def call(self, method, params):
        """The result of one JSON-RPC call (may be None: getTransaction of an unknown signature). Raises Budget,
        Blocked or RpcError (its code: the JSON-RPC error's; out of tries: the last try's JSON-RPC code when the node
        kept answering a transient error (it answered: the signature's answer, not a lost call), None when the last
        try got no JSON-RPC answer at all: a network error, a 5xx, a 429, not JSON)."""
        err, last = None, None                          # last: the last try's JSON-RPC error (code, message, data)
        for k in range(self.tries):
            why = self.budget()
            if why:
                raise Budget(why)
            self.limiter.wait(method, self.deadline)
            self.calls += 1
            self.by_method[method] += 1
            self.ids += 1
            body = json.dumps({"jsonrpc": "2.0", "id": self.ids, "method": method, "params": params}).encode()
            t_call = self.clock()
            try:
                st, hd, raw = self.transport(body)
            except (OSError, http.client.HTTPException, ValueError) as e:
                took = max(0.0, self.clock() - t_call)
                self.wire_s += took
                self._latency(method, took)             # a time-out is the tail of the latency too
                self.http["network"] += 1
                err, last = "network: %s: %s" % (type(e).__name__, str(e)[:120]), None
                self.retries += 1
                self._tick()
                self._pause(self._backoff(k))
                continue
            took = max(0.0, self.clock() - t_call)
            self.wire_s += took
            self.bytes_in += len(raw) if isinstance(raw, (bytes, bytearray, str)) else 0
            self.http[st] += 1
            self._heard(method, hd)                     # the node's word on its limits, whatever the status
            if st != 429:                               # a 429 comes back fast: never in the latency (it pulls p50
                self._latency(method, took)             # down); the JSON-RPC 429 below neither
            self._tick()
            if st == 429:
                self._on_429(method, st, hd, raw, k)
                err, last = "HTTP 429", None
                continue
            if st in (401, 403):
                raise Blocked("HTTP %s from the RPC node: it refuses this client%s" % (st, _snippet(raw)))
            if st >= 500 or st in (408, 425):
                err, last = "HTTP %s" % st, None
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
                err, last = "not a JSON-RPC answer", None
                self.retries += 1
                self._pause(self._backoff(k))
                continue
            e = doc.get("error")
            if e is not None:
                code = _dict(e).get("code")
                code = code if _int(code) else None
                self.http["rpc %s" % code] += 1
                msg = str(_dict(e).get("message") or e)
                data = _dict(e).get("data")
                if code in (429, -32429):
                    self._unlatency(method)
                    self._on_429(method, "JSON-RPC %s" % code, hd, raw, k)
                    err, last = "JSON-RPC 429: %s" % msg[:300], None
                    continue
                if code in REFUSED:                     # a refusal in the body: a stop, as the HTTP status is
                    self._error(method, code, msg, data)
                    raise Blocked("JSON-RPC %s from the RPC node: it refuses this client: %s" % (code, msg[:300]))
                self._answered()                        # the node answered: it did not throttle
                self._error(method, code, msg, data)
                if code in TRANSIENT:
                    err, last = "JSON-RPC %s: %s" % (code, msg[:300]), (code, msg, data)
                    self.retries += 1
                    self._pause(self._backoff(k))
                    continue
                raise RpcError("JSON-RPC %s: %s" % (code, msg[:2000]), code=code, message=msg, data=data)
            self._answered()
            self.ok += 1
            return doc.get("result")
        if last is not None:                            # the node kept answering an error: its answer, with its code
            raise RpcError("gave up after %d tries (%s)" % (self.tries, err), code=last[0], message=last[1],
                           data=last[2])
        raise RpcError("gave up after %d tries (%s)" % (self.tries, err))

    def _latency(self, method, took):
        self.lat[method].append(took)
        self.lat_n[method] += 1

    def _unlatency(self, method):
        """A JSON-RPC 429 (in an HTTP 200) is no latency either: the sample just taken is dropped."""
        if self.lat.get(method):
            self.lat[method].pop()
            self.lat_n[method] -= 1

    def _heard(self, method, hd):
        """An answer's x-ratelimit-* headers -> the limiter; a new or changed stated limit is said (SAY_LIMITS)."""
        h = rate_headers(hd)
        if not h or not callable(getattr(self.limiter, "learn", None)):
            return
        self.heard += 1
        changes = self.limiter.learn(method, h)
        if changes:
            self.limit_changes += 1
            if self.limit_lines < SAY_LIMITS:
                self.limit_lines += 1
                self._say("rpc · the node states its limits (%s, on a %s answer at +%.1f s): %s" % (
                    "; ".join(changes), method, self.clock() - self.t_start,
                    self.limiter.stated_text(remaining=False)))

    def _answered(self):
        self.streak_429 = 0
        if callable(getattr(self.limiter, "ok", None)):
            self.limiter.ok()

    def _error(self, method, code, msg, data):
        """A JSON-RPC error answer: counted; the first SAY_ERRORS of each code into the log in full (the probe's
        message was cut at 160 characters: the parameter the node asked for was lost)."""
        self.errors[code] += 1
        if code not in self.error_text:
            self.error_text[code] = msg[:2000]
        if self.errors[code] <= SAY_ERRORS:
            self._say("rpc · JSON-RPC error %s from %s (%d%s of this code): %s%s" % (
                code, method, self.errors[code], {1: "st", 2: "nd", 3: "rd"}.get(self.errors[code], "th"), msg[:2000],
                (" · data: %s" % json.dumps(data)[:500]) if data is not None else ""))

    def _on_429(self, method, status, hd, raw, k):
        self.streak_429 += 1
        self.retries += 1
        now = self.clock()
        n_m, n_all = self.limiter.recent(method, now) if callable(getattr(self.limiter, "recent", None)) else (0, 0)
        before = (self.limiter.per_method, self.limiter.per_ip)
        cut = self.limiter.slow()                       # the limiter groups a burst into one cut
        self.recent_429.append(now)
        lim_n, lim_s = self.max_429_window
        while self.recent_429 and self.recent_429[0] < now - lim_s:
            self.recent_429.popleft()
        ra = retry_after(hd)
        n = getattr(self.limiter, "n429", 0) or sum(1 for _ in self.recent_429)
        node = _dict(getattr(self.limiter, "heard", {})).get(method) or {}
        lim_for = getattr(self.limiter, "limit_for", None)
        rec = {"t": round(now - self.t_start, 1), "method": method, "status": status, "retry_after": ra,
               "ours_10s": [n_m, n_all], "limits": [before, (self.limiter.per_method, self.limiter.per_ip)],
               "cut": bool(cut), "streak": self.streak_429, "node": dict(node),
               "limit": lim_for(method) if callable(lim_for) else None}
        if len(self.log_429) < 50:
            self.log_429.append(rec)
        if n <= SAY_429 or n % 50 == 0:
            heads = ", ".join("%s: %s" % (h, str(v)[:80]) for h, v in sorted(_dict(hd).items()))[:800]
            self._say("rpc · 429 #%d at +%.1f s: %s %s · our calls in the 10 s before: %d of this method, %d in "
                      "all · limits %d/%d -> %d/%d per 10 s%s%s · streak %d · Retry-After %s · headers {%s} · "
                      "body %s" % (
                          n, now - self.t_start, method, status, n_m, n_all, before[0], before[1],
                          self.limiter.per_method, self.limiter.per_ip, " (cut)" if cut else " (no cut: same burst)",
                          (" · %s at most %d per 10 s by the node's stated %d" % (
                              method, rec["limit"], self.limiter.stated[method]))
                          if rec["limit"] is not None and method in _dict(getattr(self.limiter, "stated", {}))
                          else "", self.streak_429, "-" if ra is None else "%g s" % ra, heads,
                          _snippet(raw, 200)[2:] or "-"))
        if self.streak_429 >= self.max_429:
            raise Blocked("%d answers in a row were 429 (too many requests): the run stops rather than hammer the "
                          "node" % self.streak_429)
        if len(self.recent_429) >= lim_n:
            raise Blocked("%d answers were 429 (too many requests) in %g s: the run stops rather than hammer the "
                          "node" % (len(self.recent_429), lim_s))
        self._pause(ra if ra is not None else self._backoff(k))

    def _tick(self):
        """An "rpc ·" line every tick_s (the log's timestamps are real with PYTHONUNBUFFERED)."""
        now = self.clock()
        t0, c0 = self.last_tick
        if self.say is None or now - t0 < self.tick_s:
            return
        self.last_tick = (now, self.calls)
        self._say("rpc · " + self.pace_line(rate_now=(self.calls - c0) / (now - t0) if now > t0 else None))

    def latency(self, method=None):
        """{"n", "mean", "p50", "p90", "max"} in seconds over the last 500 calls of a method (None: all of them): the
        transport's time of each answer that is not a 429, and of each network error (a time-out is the tail)."""
        xs = sorted(self.lat.get(method, ()) if method is not None else [x for q in self.lat.values() for x in q])
        if not xs:
            return {"n": 0, "mean": None, "p50": None, "p90": None, "max": None}
        q = lambda p: xs[min(len(xs) - 1, int(p * (len(xs) - 1) + 0.5))]
        return {"n": self.lat_n[method] if method is not None else sum(self.lat_n.values()),
                "mean": round(sum(xs) / len(xs), 3), "p50": round(q(0.5), 3), "p90": round(q(0.9), 3),
                "max": round(xs[-1], 3)}

    def bound(self, method="getTransaction"):
        """What binds one connection's pace for `method` -> None (fewer than 20 answers), else {"allowed": the calls a
        second the limiter allows it NOW (its current limits, not the configured ones: after a cut those bind),
        "configured", "one": what one connection does at the method's own latencies under the limiter's spacing (a
        call each max(its latency, the spacing): 1 / the mean of that; a slow answer is never made up by a fast one),
        "share": one / allowed, "verdict": "LATENCY-BOUND" (share under LATENCY_BOUND: a second connection would gain
        up to 1 / share) or "limiter-bound"}. The mean decides, never the p50: a heavy tail is what costs."""
        xs = list(self.lat.get(method, ()))
        lm = self.limiter
        if len(xs) < 20:
            return None
        per_m = lm.limit_for(method) if callable(getattr(lm, "limit_for", None)) else lm.per_method
        per_ip = lm.ip_limit() if callable(getattr(lm, "ip_limit", None)) else lm.per_ip
        allowed = per_m / lm.window                     # what binds NOW: a cut, or the node's stated limit
        gap = max(lm.window / per_m, lm.window / per_ip, lm.min_gap) if getattr(lm, "even", True) else \
            lm.min_gap                                  # the spacing the limiter puts between two of its calls
        one = 1.0 / max(1e-9, sum(max(x, gap) for x in xs) / len(xs))
        share = one / allowed
        return {"allowed": round(allowed, 3), "configured": round(getattr(lm, "max_method", lm.per_method) / lm.window,
                                                                  3),
                "one": round(one, 3), "mean": round(sum(xs) / len(xs), 3), "share": round(share, 3),
                "verdict": "LATENCY-BOUND" if share < LATENCY_BOUND else "limiter-bound"}

    def pace_line(self, rate_now=None):
        """The client's pace in one line: elapsed, calls, calls a second (lately and overall), the limits now and
        lowest, cuts and raises, the time waited, each method's latency, the bytes in, where the time went (on the
        wire, waiting for the limiter, in backoff) and whether one connection's latency or the limiter binds
        (bound)."""
        el = max(1e-9, self.clock() - self.t_start)
        lm = self.limiter
        parts = ["+%.0f s · %d calls (%s/s lately, %.2f/s overall)" % (
            el, self.calls, "-" if rate_now is None else "%.2f" % rate_now, self.calls / el),
            "limits %d/%d per 10 s of %d/%d (lowest %d/%d; %d cuts, %d raises, %d x 429%s)" % (
                lm.per_method, lm.per_ip, getattr(lm, "max_method", lm.per_method), getattr(lm, "max_ip", lm.per_ip),
                getattr(lm, "low_method", lm.per_method), getattr(lm, "low_ip", lm.per_ip), lm.slowed,
                getattr(lm, "raised", 0), getattr(lm, "n429", self.http.get(429, 0)),
                ("; ceiling %d/%d" % (lm.ceil_method, lm.ceil_ip)) if getattr(lm, "ceil_method", None) else ""),
            "waited %.0f s, backoff %.0f s" % (lm.waited, self.backoff_total)]
        st = lm.stated_text() if callable(getattr(lm, "stated_text", None)) else ""
        if st:
            parts.append("the node states: " + st)
        parts += [
            "time on the wire %.0f %%, waiting for the limiter %.0f %%, in backoff %.0f %%" % (
                100.0 * self.wire_s / el, 100.0 * lm.waited / el, 100.0 * self.backoff_total / el)]
        for m in sorted(self.lat):
            la = self.latency(m)
            if la["n"]:
                parts.append("%s mean %.2f s p50 %.2f s p90 %.2f s max %.2f s (n %d)" % (
                    m, la["mean"], la["p50"], la["p90"], la["max"], la["n"]))
        parts.append("%.1f MB in" % (self.bytes_in / 1e6))
        b = self.bound("getTransaction")
        if b is not None:
            parts.append("getTransaction on one connection does %.1f/s at its latencies, the limiter allows %.1f/s now "
                         "(%.1f/s configured): %s" % (b["one"], b["allowed"], b["configured"], b["verdict"]) + (
                             " (a second connection would gain up to %.0f %%)" % (100.0 * (1.0 / b["share"] - 1.0))
                             if b["verdict"] == "LATENCY-BOUND" else ""))
        if self.version_switch:
            parts.append("maxSupportedTransactionVersion %d (was %d)" % (self.version_switch[1],
                                                                        self.version_switch[0]))
        return " · ".join(parts)

    def stats(self):
        lm = self.limiter
        return {"calls": self.calls, "ok": self.ok, "by_method": dict(self.by_method),
                "answers": {str(k): v for k, v in self.http.items()}, "retries": self.retries,
                "backoff_s": round(self.backoff_total, 1), "limiter_wait_s": round(lm.waited, 1),
                "slowed": lm.slowed, "raised": getattr(lm, "raised", 0), "n429": getattr(lm, "n429", 0),
                "per_ip": lm.per_ip, "per_method": lm.per_method,
                "lowest_per_ip": getattr(lm, "low_ip", lm.per_ip),
                "lowest_per_method": getattr(lm, "low_method", lm.per_method),
                "elapsed_s": round(self.clock() - self.t_start, 1),
                "calls_per_s": round(self.calls / max(1e-9, self.clock() - self.t_start), 3),
                "latency": {m: self.latency(m) for m in sorted(self.lat)}, "bytes_in": self.bytes_in,
                "wire_s": round(self.wire_s, 1), "bound": self.bound("getTransaction"),
                "ceiling": [lm.ceil_method, lm.ceil_ip] if getattr(lm, "ceil_method", None) else None,
                "errors": {str(k): v for k, v in self.errors.items()},
                "error_text": {str(k): v for k, v in self.error_text.items()},
                "tx_version": self.tx_version,
                "version_switch": list(self.version_switch[:2]) if self.version_switch else None,
                "first_429": self.log_429, "heard": self.heard, "limit_changes": self.limit_changes,
                "stated": dict(getattr(lm, "stated", {}) or {}), "stated_ip": getattr(lm, "stated_ip", None),
                "conn_limit": getattr(lm, "conn_limit", None), "tier": getattr(lm, "tier", None),
                "effective": (lm.limits().get("effective") if callable(getattr(lm, "limits", None)) else None),
                "holds": getattr(lm, "holds", 0), "held_s": round(getattr(lm, "held", 0.0), 1),
                "stated_text": lm.stated_text() if callable(getattr(lm, "stated_text", None)) else ""}


def _snippet(raw, n=160):
    try:
        s = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    except Exception:                                   # noqa: BLE001
        return ""
    s = " ".join(s.split())[:n]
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


def fits_cap(s, max_tx=None):
    """A summary read under the cap max_tx itself (None: any cap): the cap is part of the data's identity, since the
    copier's rule "copy only buys among a coin's first N transactions" must be the same N for every coin and both
    parts of the study's split. Cut by a cap ("cap: N transactions ...", summ["cap"]): that cap exactly (a coin cut at
    5000 holds buys past the 200th, one cut at 200 lacks the 5000 run's); otherwise (complete, or cut by a budget, a
    hole, ...) fetched under max_tx itself (its "max_tx"; an older summary has none: never fits a given cap). Never
    "a coin of another cap's run that stayed under max_tx transactions" (the review's study/R2): which of that run's
    coins survived would then depend on the coin's own activity (its quiet ones kept, its busy ones dropped), and the
    dropped ones are the oldest, the first part of the study's create-time split, so selection would run on a part
    stripped of busy coins while the held-out part keeps its capped busy ones. Whole runs, never single coins: another
    cap's coin is read again by a fetch at max_tx while it is in that run's pool (a quiet one costs about its txs in
    calls), else left out of the study, quiet and busy alike (by its run and create time, never by its activity). A
    complete coin under the same cap may hold more than max_tx (the rest of the max_tx-th one's second).
    copystudy.best_summary uses the same test."""
    if max_tx is None:
        return True
    if not isinstance(s, dict):
        return False
    n = int(max_tx)
    m = CAP_RE.match(str(s.get("why") or ""))
    if m:
        return int(m.group(1)) == n
    got = s.get("max_tx")
    return bool(_int(got) and got == n)


def is_done(s, window_s=None, slack_s=None, max_tx=None):
    """A summary that needs no new fetch: complete, or cut by the transaction cap alone (a retry at the same cap would
    stop there again: "cap: N transactions" with nothing after it; one with a hole before the cap, "cap: N
    transactions; missing M", is not: holes_final decides, as for any hole, and a decoder fix (DECODER_REV) reads it
    again), and (window_s / slack_s given: this run's) fetched with at least this window after the create and from at
    least this far before it: a run with a longer --window-s fetches the shorter ones again, never mixes them in
    silently; the same for the cap (max_tx given: this run's, fits_cap): only a read under this cap is done, so a coin
    cut at 200 is fetched again by a run with --max-tx 5000, and any coin read under 5000 (cut there, or complete,
    quiet or busy: by its run, never by its activity) is fetched again by a run with 200 (one cut at 5000 holds buys
    past the 200th: another rule; about 2 N calls; a quiet one about its txs). A probe's never is (the probe checks
    the decoder: the full run fetches its coins again, and the study never uses it)."""
    if not isinstance(s, dict) or s.get("probe"):
        return False
    why = str(s.get("why") or "")
    if s.get("complete") is not True:
        m = CAP_RE.match(why)
        if why.split(":")[0] not in FINAL_WHY or m is None or why[m.end():].strip():
            return False                                # not cut by the cap alone (a hole before it: holes_final)
    if not fits_cap(s, max_tx):
        return False
    return _covers(s, window_s, slack_s)


def _covers(s, window_s=None, slack_s=None):
    """A summary fetched with at least this window after the create and from at least this far before it."""
    if window_s is not None and not (num(s.get("window_s")) or 0.0) >= float(window_s) - 1e-6:
        return False
    if slack_s is not None:
        t0, lo = num(s.get("t0")), num(s.get("lo"))
        if t0 is None or lo is None or lo > t0 - float(slack_s) + 1e-6:
            return False
    return True


def holes_final(ss, window_s=None, slack_s=None, max_tx=None):
    """A coin's summaries (one per run) -> True when it needs no new fetch although it is not complete: its fetches
    read every transaction of the window (or up to the cap: "cap: N transactions; missing M") but some (why "missing
    ..." / "undecodable ...": no budget or block ended them) HOLE_SAME times with the same first hole (the chain's or
    the node's: a v2 or another shape the decoder does not know, a transaction the node never has), or HOLE_MAX times
    with any, by this decoder (DECODER_REV) with at least this window and slack and (max_tx given: this run's) under
    this cap (fits_cap), never a probe's. Without it such a coin came first again in every run's seeded order and was
    read again from scratch, forever, before any new coin; with it a capped coin with a hole costs about N calls a try,
    HOLE_MAX tries at most, and a decoder fix (DECODER_REV) reads it again. A budget's cut "(after missing N)" never
    counts (startswith, never "in"). The study uses it up to its covered_to (the first hole) as it would anyway:
    copystudy.best_summary."""
    firsts = collections.Counter()
    n = 0
    for s in ss or ():
        if not isinstance(s, dict) or s.get("probe") or s.get("complete") is True or s.get("decoder") != DECODER_REV:
            continue
        if not fits_cap(s, max_tx):
            continue
        why = str(s.get("why") or "")
        m = CAP_RE.match(why)
        if m:
            why = why[m.end():].lstrip("; ")            # the holes before the cap: the same rule as any hole
        if not (why.startswith("missing") or why.startswith("undecodable")) or not _covers(s, window_s, slack_s):
            continue
        n += 1
        sig = _dict(s.get("hole")).get("sig")
        if isinstance(sig, str):
            firsts[sig] += 1
    return n >= HOLE_MAX or any(c >= HOLE_SAME for c in firsts.values())


# ---------------------------------------------------------------- one coin

def fetch_coin(rpc, coin, window_s=600.0, slack_s=120.0, max_tx=DEFAULTS["max_tx"], max_pages=100, encoding="json",
               show=None, raw_keep=None, note=None, seen=None, null_tries=NULL_TRIES):
    """Every trade of one coin in [t0 - slack_s, t0 + window_s] -> (trade lines, its summary line). Budget and Blocked
    end it early: the summary says so (and how far it got: covered_to) and the exception goes on to the caller, in
    the summary's "_stop". show(text): the probe's verbose lines; raw_keep(kind, tx): the probe's raw dumps; note(text):
    the lines every run prints (a version switch, the structure of a transaction not understood); seen: the run's
    Counter of the structures printed (a fresh one when None)."""
    t0 = float(coin["t0"])
    lo, hi = t0 - float(slack_s), t0 + float(window_s)
    calls0 = rpc.calls
    clock0 = rpc.clock()
    summ = {"k": "coin", "mint": coin["mint"], "curve": coin["curve"], "t0": t0, "creator": coin.get("creator"),
            "symbol": coin.get("symbol"), "sol_usd": coin.get("sol_usd"), "window_s": float(window_s), "lo": lo,
            "hi": hi, "sigs": 0, "txs": 0, "trades": 0, "buys": 0, "sells": 0, "failed_tx": 0, "missing": 0,
            "pages": 0, "calls": 0, "paths": {p: 0 for p in PATHS}, "tx_kinds": {k: 0 for k in TX_KINDS},
            "foreign": 0, "other_mint": 0, "dupes": 0, "truncated": 0, "cpi_tags": {"le": 0, "sha": 0},
            "chain": [0, 0], "complete": False,
            "why": None, "covered_to": None, "create_slot": None, "create_t": None, "first_slot": None,
            "first_t": None, "versions": {}, "undecodable": {}, "errors": {}, "flags": {},
            "nulls": {"asked_again": 0, "recovered": 0, "still_missing": 0, "not_asked": 0},
            "tx_version": getattr(rpc, "tx_version", TX_VERSION), "seconds": 0.0, "hole": None,
            "decoder": DECODER_REV, "cap": None, "max_tx": int(max_tx)}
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
            stop = _fetch_txs(rpc, coin, sigs, summ, lines, max_tx, encoding, show, raw_keep, note,
                              seen if seen is not None else collections.Counter(), null_tries)
    except (Budget, Blocked) as e:
        stop = e
        summ["why"] = ("budget: %s" % e) if isinstance(e, Budget) else "blocked: %s" % e
    except RpcError as e:
        summ["why"] = "error: %s" % str(e)[:200]
    summ["calls"] = rpc.calls - calls0
    summ["seconds"] = round(rpc.clock() - clock0, 1)
    summ["tx_version"] = getattr(rpc, "tx_version", TX_VERSION)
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
                                           "maxSupportedTransactionVersion": getattr(rpc, "tx_version", TX_VERSION),
                                           "commitment": "confirmed"}])
    except RpcError:
        return None
    sigs = _dict(blk).get("signatures")
    sig = next((x for x in _list(sigs) if isinstance(x, str) and b58decode(x) is not None), None)
    if sig is not None:
        summ["jumps"] = summ.get("jumps", 0) + 1
    return sig


VERSION_ASKED = re.compile(r"maxSupportedTransactionVersion\W{0,4}(\d{1,3})")
VERSION_SEEN = re.compile(r"[Tt]ransaction version \((\d{1,3})\)")


def named_version(ex):
    """The version a -32015 answer names: the "maxSupportedTransactionVersion": N it asks for, else the N of its
    "Transaction version (N)"; None when neither (or not 0..255)."""
    data = getattr(ex, "data", None)
    text = "%s %s" % (getattr(ex, "message", None) or ex, json.dumps(data) if data is not None else "")
    for rx in (VERSION_ASKED, VERSION_SEEN):
        m = rx.search(text)
        if m and 0 <= int(m.group(1)) <= 255:
            return int(m.group(1))
    return None


def _switch_version(rpc, ex, say, sig):
    """A -32015 naming a version above the run's: switch to it, once a run (rpc.version_switch), and say so with the
    node's full message. -> True when it switched (the caller asks the signature again, once)."""
    v = named_version(ex)
    old = getattr(rpc, "tx_version", TX_VERSION)
    if v is None or v <= old or getattr(rpc, "version_switch", None) is not None:
        return False
    msg = getattr(ex, "message", None) or str(ex)
    rpc.tx_version = v
    rpc.version_switch = (old, v, msg)
    say("wallets · the node answered JSON-RPC -32015 for %s: \"%s\" -> maxSupportedTransactionVersion %d for the "
        "rest of the run (was %d; this happens once a run: another -32015 is undecodable, never asked again)" % (
            sig[:16], msg[:2000], v, old))
    return True


def _blank(kind, why, version="-"):
    """An outcome without a transaction (the decoder's shape): a null, an error, a version not served."""
    return {"kind": kind, "trades": [], "why": why, "slot": None, "t": None, "foreign": 0, "other_mint": 0,
            "dupes": 0, "truncated": False, "tags": collections.Counter(), "version": version, "notes": [], "bad": []}


def _vtag(v):
    return {"legacy": "legacy", "none": "v?", "-": "-"}.get(v, "v" + str(v))


def _bump(d, k, n=1):
    d[k] = d.get(k, 0) + n


def _fetch_txs(rpc, coin, sigs, summ, lines, max_tx, encoding, show, raw_keep, note=None, seen=None,
               null_tries=NULL_TRIES):
    """getTransaction for each signature (the oldest first) into lines; the summary's counts. -> the Budget / Blocked
    that stopped it, or None. A null answer (or a call out of tries) is asked again, up to null_tries times, after the
    coin's other transactions (NULL_COMMITMENTS: "confirmed", then "finalized"); still null it is "missing"; summ
    ["nulls"]: asked_again = recovered + still_missing + not_asked (the cap or the budget came first). A JSON-RPC
    error with a code is the node's answer for it: never asked again ("missing", its code in summ["errors"]); a
    -32015 (a transaction version above maxSupportedTransactionVersion) that names a higher version switches the run
    to it once (_switch_version) and asks again at once; any other -32015 is "undecodable". covered_to: the blockTime
    of the first transaction not read (cut by the cap or the budget, missing, undecodable, or still waiting to be
    asked again when the coin ends: one asked again and answered is read, never a cut): every trade before it is in
    the file. why: the budget / a block first, else the cap ("cap: N transactions"; "cap: N transactions; missing M"
    when a hole came before it: final only through holes_final, as a "missing" one), else the holes
    ("missing M, undecodable U"); the first hole (the oldest) in summ["hole"] {"sig", "pos", "kind", "slot"}
    (holes_final; fetch's coin line prints its signature in full, its slot and the coin's curve: the workflow's
    explain input, "sig=..." or "curve=... slot=...", is copied from the log, for a hole no DUMP line shows too).
    chain: the reserves chain over the final lines in their place (a recovered one too: only a real hole breaks it).
    show: the probe's lines (and the structure of the first SKELETONS transactions of each version); note: every
    run's (the structure of the first few not understood, and DUMPS raw dumps of the blobs of a hole: _dump_bad).
    THE CAP (max_tx) counts the first asks of the transactions that did not fail (a failed one, "err" in the
    signature list, is counted and never fetched, never toward the cap: a coin sniped by 8000 failing bots is not
    "busy"), in the list's order: the window's oldest first (the pages come newest first and are reversed whole).
    It is a rule a live copier can follow as the coin trades ("copy only buys among a coin's first N transactions"),
    the same for every coin, blind to how the coin did. blockTime is whole seconds and the node's order of the
    transactions WITHIN a slot is its own, so the cap never ends inside a second: past the N-th transaction the
    others of ITS second are read too (summ["cap"]["rest"], at most N more), and covered_to is the blockTime of the
    first transaction not read: a later second, so every transaction that did not fail with a blockTime before
    covered_to was read (the study's cut is "before covered_to"). Should that second hold more than N more (no coin
    seen comes near: about 400 trades a second would be the program's compute limit per account), the cut falls at
    that second instead (covered_to = its blockTime, summ["cap"]["whole"] false): the read part of it is in the file,
    but the study drops it, never half a second. At the cap the first asks stop; the ones waiting are still asked
    again (a null in the cap's second cuts there if it stays null)."""
    mint, curve = coin["mint"], coin["curve"]
    seen = seen if seen is not None else collections.Counter()
    nulls = summ["nulls"]
    fetched = 0                                         # first asks of transactions that did not fail (the cap's)
    cap_t, rest = None, 0                               # the N-th one's blockTime; read past N to finish its second
    prev = None                                         # the last trade with reserves: does the next one chain?
    prev_pos = -1                                       # its place
    wpos = {}                                           # signature -> place of the ones waiting to be asked again
    waiting = {}                                        # signature -> blockTime: no answer yet, asked again later
    last_bt = summ["lo"]
    state = {"stop": None, "cap": None, "hole": None}   # why it stopped (budget / blocked), the cap's why, first hole

    def say(text):
        if note is not None:
            note(text)
        elif show is not None:
            show(text)

    def cut(bt):
        b = bt if bt is not None else summ["lo"]
        summ["covered_to"] = b if summ["covered_to"] is None else min(summ["covered_to"], b)

    def hole(pos, sig, bt, kind, slot=None):
        cut(bt)
        if state["hole"] is None or pos < state["hole"]["pos"]:
            state["hole"] = {"sig": sig, "pos": pos, "kind": kind, "slot": slot}

    def finish(ex=None):
        nulls["not_asked"] = len(waiting)
        if waiting:                                     # still waiting to be asked again: not read
            cut(min(waiting.values()))
        lines.sort(key=lambda x: (x["pos"], x["ix"]))   # a transaction asked again comes back in its place
        n_u = summ["tx_kinds"]["undecodable"]
        holes = ", ".join(x for x in ("missing %d" % summ["missing"] if summ["missing"] else "",
                                      "undecodable %d" % n_u if n_u else "") if x)
        if state["stop"]:
            summ["why"] = state["stop"] + (" (after %s)" % holes if holes else "")
        elif state["cap"]:
            summ["why"] = state["cap"] + ("; %s" % holes if holes else "")
        elif holes:
            summ["why"] = holes
        if state["hole"] is not None:
            summ["hole"] = state["hole"]
        summ["chain"] = chain_count(lines)
        return ex

    pending = [(pos, e, 0, None) for pos, e in enumerate(sigs)]
    k = 0
    while k < len(pending):
        pos, e, ask, bt = pending[k]
        k += 1
        sig = e["signature"]
        if ask == 0:
            bt = num(e.get("blockTime"))
            if bt is None:
                bt = last_bt                            # no blockTime in the list: no later than the one before it
            last_bt = bt
            if e.get("err") is not None:
                summ["failed_tx"] += 1
                summ["tx_kinds"]["failed"] += 1
                continue
            if fetched >= max_tx:
                if bt == cap_t and rest < max_tx:
                    rest += 1                           # the rest of the N-th one's second: never half a second
                else:
                    state["cap"] = "cap: %d transactions" % max_tx
                    cut(bt)                             # a later second; or (over the bound) this one, dropped whole
                    left = [p for p in pending[k:] if p[2] == 0]
                    n_failed = sum(1 for p in left if p[1].get("err") is not None)
                    summ["failed_tx"] += n_failed       # the window's failed ones are all counted, cap or not
                    summ["tx_kinds"]["failed"] += n_failed
                    summ["cap"] = {"n": max_tx, "t": cap_t, "rest": rest, "whole": bt != cap_t, "next_t": bt,
                                   "unread": 1 + len(left) - n_failed}  # the ones that did not fail, never read
                    pending[k:] = [p for p in pending[k:] if p[2] > 0]     # no more first asks; the waiting still
                    continue
            fetched += 1
            if fetched == max_tx:
                cap_t = bt
        tx, err = None, None
        try:
            for again in (False, True):
                opts = {"encoding": encoding,
                        "maxSupportedTransactionVersion": getattr(rpc, "tx_version", TX_VERSION),
                        "commitment": NULL_COMMITMENTS[min(ask, len(NULL_COMMITMENTS) - 1)]}
                try:
                    tx, err = rpc.call("getTransaction", [sig, opts]), None
                    break
                except RpcError as ex:
                    err = ex
                    if getattr(ex, "code", None) is not None:
                        _bump(summ["errors"], str(ex.code))
                    if again or getattr(ex, "code", None) != VERSION_NOT_SUPPORTED or \
                            not _switch_version(rpc, ex, say, sig):
                        break
        except (Budget, Blocked) as ex:
            state["stop"] = ("budget: %s" % ex) if isinstance(ex, Budget) else "blocked: %s" % ex
            cut(bt)
            return finish(ex)
        d = None
        if err is not None:
            code = getattr(err, "code", None)
            if code == VERSION_NOT_SUPPORTED:
                v = named_version(err)
                d = _blank("undecodable", "transaction version %s not served at maxSupportedTransactionVersion %d "
                                          "(-32015)" % ("?" if v is None else v, getattr(rpc, "tx_version", -1)),
                           "?" if v is None else str(v))
            elif code is not None:
                d = _blank("missing", "JSON-RPC error %s: %s" % (code, str(getattr(err, "message", "") or "")[:120]))
        if d is None and tx is None:                    # null, or no answer at all: asked again later (bounded)
            if ask < null_tries:
                if ask == 0:
                    nulls["asked_again"] += 1
                waiting[sig] = bt
                wpos[sig] = pos
                pending.append((pos, e, ask + 1, bt))
                if show:
                    show("    %s: %s, asked again after the coin's other transactions (%d of %d)" % (
                        sig[:16], "no answer (%s)" % str(err)[:120] if err is not None else "null", ask + 1,
                        null_tries))
                continue
            d = _blank("missing", ("no answer (%s)" % str(err)[:160] if err is not None else "no transaction (null)")
                       + (" after %d asks" % (ask + 1) if ask else ""))
        waiting.pop(sig, None)
        wpos.pop(sig, None)
        if d is None:
            d = decode_tx(tx, mint, curve)
        if ask > 0:
            nulls["recovered" if tx is not None else "still_missing"] += 1
        if d["t"] is None:
            d["t"] = num(e.get("blockTime"))
        if d["slot"] is None:
            d["slot"] = e.get("slot") if _int(e.get("slot")) else None
        summ["txs"] += 1
        summ["tx_kinds"][d["kind"]] += 1
        _bump(summ["versions"], d["version"])
        for n in d["notes"]:
            _bump(summ["flags"], n)
        for f in ("foreign", "other_mint", "dupes"):
            summ[f] += d[f]
        summ["truncated"] += 1 if d["truncated"] else 0
        for tg, c in d["tags"].items():
            summ["cpi_tags"][tg] += c
        if d["kind"] == "missing":
            summ["missing"] += 1
            hole(pos, sig, bt, "missing", d["slot"])
        shown = False
        if show and tx is not None and seen["version " + d["version"]] < SKELETONS:
            seen["version " + d["version"]] += 1
            shown = True
            show("    %s %s" % (sig[:12], skeleton(tx, d)))
        if d["kind"] == "undecodable":
            why = str(d["why"] or "?")
            _bump(summ["undecodable"], why[:100])
            hole(pos, sig, bt, "undecodable", d["slot"])
            head = "undecodable " + why.split("(")[0].strip()[:60]
            if tx is not None and not shown and seen[head] < 3:
                seen[head] += 1
                say("wallets · %s %s: %s" % (head, sig[:16], skeleton(tx, d)))
            _dump_bad(say, seen, sig, d, mint)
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
            ok = None                                   # the probe's live hint (the summary's chain: chain_count)
            later = any(prev_pos < p < pos for p in wpos.values())     # one before it is asked again later
            if ask == 0 and prev is not None and t["rsol"] is not None and prev["rsol"] is not None and \
                    not later:
                ok = _chains(prev, t)
            if t["rsol"] is not None and ask == 0:      # one asked again is out of order: never in the live hint
                prev, prev_pos = t, pos
            lines.append(line)
            if show:
                show("    %s %s slot %s %s %s %-4s %s %.4f SOL %s tokens · after: vsol %s vtok %s rsol %s%s%s" % (
                    sig[:12], _vtag(d["version"]), d["slot"],
                    ("%+.0f s" % (d["t"] - coin["t0"])) if d["t"] is not None else "?",
                    t["path"], "BUY" if t["buy"] else "SELL", t["wallet"][:8], t["sol"], "{:,.0f}".format(t["tokens"]),
                    _g(t["vsol"]), _g(t["vtok"]), _g(t["rsol"]),
                    (" · one before it is asked again: the chain is checked at the end" if later and ask == 0
                     else "") if ok is None else (" · chains" if ok else " · DOES NOT CHAIN"),
                    _std_note(t)))
        if show and d["kind"] != "trade":
            show("    %s %s slot %s: %s%s" % (sig[:12], _vtag(d["version"]), d["slot"], d["kind"],
                                             (" (%s)" % d["why"]) if d["why"] else ""))
    return finish(None)


def _dump_bad(say, seen, sig, d, mint):
    """The raw blobs of a hole (decode_tx's "bad": the mint's TradeEvent-tagged blobs that do not parse, and its
    event CPIs whose program is not resolved) into the log, probe and full runs alike: the signature in full, the
    slot, the blob's path and length against EVENT_LEN, which check failed (event_check) and its first HEX_BYTES
    bytes in hex; DUMPS a run at most (seen["dumps"]: the run's count; seen["dumps_left_out"] the blobs past the
    bound, both in fetch's report "dumps" and its summary line: one bad coin or a decoder break). The skeleton never
    shows a blob; without the bytes nobody could tell why the probe's Gc8bCfM7EqgMQajB "does not parse" (run
    46510588267)."""
    bad = d.get("bad") or []
    for j, (path, raw) in enumerate(bad):
        if seen["dumps"] >= DUMPS:
            seen["dumps_left_out"] += 1
            continue
        seen["dumps"] += 1
        chk = event_check(raw) if path != "unresolved" or parse_trade_event(raw) is None else \
            "parses, but its program index is past the keys (the program is not known)"
        say("wallets · DUMP %d/%d · %s blob %d of %d of mint %s · signature %s · slot %s · %d bytes (EVENT_LEN %d)"
            " · check: %s · hex %s" % (seen["dumps"], DUMPS, path, j + 1, len(bad), mint, sig, d.get("slot"),
                                       len(raw), EVENT_LEN, chk, hexdump(raw)))


def _chains(a, b):
    """Does trade b's curve follow trade a's (a's real SOL + b's SOL in or out = b's real SOL, within 2 lamports)?"""
    want = a["rsol"] + (b["sol"] if b["buy"] else -b["sol"])
    return abs(want - b["rsol"]) <= 2e-9 + 1e-12 * abs(want)


def chain_count(lines):
    """[pairs that chain, pairs checked] over a coin's trade lines in their place (pos, ix): each trade with reserves
    against the one with reserves before it. A transaction asked again and answered is in its place (it chains); a
    hole (a transaction not read) breaks the chain there, as it should."""
    out, prev = [0, 0], None
    for x in sorted(lines, key=lambda y: (y["pos"], y["ix"])):
        if x.get("rsol") is None or x.get("sol") is None:
            continue
        if prev is not None:
            out[0] += 1 if _chains(prev, x) else 0
            out[1] += 1
        prev = x
    return out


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
          tag=None, now=None, say=_print, cfg=None, slack_s=120.0, max_tx=DEFAULTS["max_tx"], max_pages=100,
          encoding="json", runs=1):
    """The whole fetch (the module's doc) -> its report dict. rpc: an Rpc (the tests' fake transport and clock).
    runs: the chain's runs input of this run (this one and the ones still to go): done_total counts only the done
    coins the chain's final study can still use (the review's ops/R5-1): created after keep_from, the tapes' 14 days
    (TAPES_KEEP_H) back from when that study runs (RUN_H a run still to go). The trades are kept 30 days, the study
    leaves out every coin created before its downloaded tapes start (copystudy.load), so counting them all stopped a
    chain re-dispatched 14 to 30 days after an earlier one as "target reached" after one run, the study judging a
    fraction of the target. done_all: every done coin (the log)."""
    now = time.time() if now is None else float(now)
    tag = tag or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    coins, _, counts = tape_coins(tapes, cfg)
    summaries, _ = read_trades(out, trades=False) if os.path.isdir(out) else ({}, {})
    done = {m for m, ss in summaries.items() if any(is_done(s, window_s, slack_s, max_tx) for s in ss)}
    holed = {m for m, ss in summaries.items() if m not in done and holes_final(ss, window_s, slack_s, max_tx)}
    done |= holed                                       # their hole again and again: never read again (holes_final)
    left_runs = max(0, min(int(runs or 1), RUNS_CAP) - 1)
    keep_from = now - (TAPES_KEEP_H - RUN_H * left_runs) * 3600.0     # older: the final study's tapes never reach it

    def t0_of(m):                                       # the tape's create time, else the earliest summary's
        t = num((coins.get(m) or {}).get("t0"))
        return t if t is not None else min((num(x.get("t0")) for x in summaries.get(m, [])
                                            if num(x.get("t0")) is not None), default=None)

    def usable(ms):                                     # the done coins the final study can still use
        return sum(1 for m in ms if (t0_of(m) or 0.0) >= keep_from)
    fresh = {m for m, c in coins.items() if c["skip"] is None and c["t0"] + window_s + 60.0 > now}
    watched = [m for m, c in coins.items() if c["skip"] is None and m not in fresh]
    n = int(probe) if probe else int(max_coins)
    pick = sample(watched, n, seed, done)
    rep = {"tag": tag, "tapes": tapes, "out": out, "settings": {
        "window_s": window_s, "slack_s": slack_s, "max_coins": max_coins, "seed": seed, "max_minutes": max_minutes,
        "max_calls": max_calls, "probe": probe, "max_tx": max_tx, "max_pages": max_pages, "encoding": encoding,
        "runs": runs, "keep_from": iso(keep_from)},
        "tape": counts, "watched": len(watched), "too_fresh": len(fresh),
        "done_before": len(done & set(watched)), "final_with_holes": len(holed & set(watched)), "picked": len(pick),
        "coins": [],
        "totals": {"trades": 0, "paths": {p: 0 for p in PATHS}, "tx_kinds": {k: 0 for k in TX_KINDS}, "complete": 0,
                   "partial": collections.Counter(), "chain": [0, 0], "foreign": 0, "truncated": 0,
                   "cpi_tags": {"le": 0, "sha": 0}, "versions": collections.Counter(),
                   "undecodable": collections.Counter(), "errors": collections.Counter(),
                   "flags": collections.Counter(), "nulls": collections.Counter()}}
    say("wallets · %d watched coins on the tapes (%d skipped at their create, %d too fresh), %d fetched before (%d "
        "of them final with a hole: the same one in %d fetches, or holes in %d); %d picked uniformly at random (seed "
        "%s)%s" % (len(watched), counts.get("skipped", 0), len(fresh), rep["done_before"], rep["final_with_holes"],
                   HOLE_SAME, HOLE_MAX, len(pick), seed, " · PROBE: every transaction shown" if probe else ""))
    rep.update(done_total=usable(done), done_all=len(done), left=len(set(watched) - done), target=int(max_coins))
    if not pick:
        rep["stopped"] = "nothing to fetch"
        return rep
    dest = os.path.join(out, tag)
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, "trades.jsonl")
    if rpc is None:
        rpc = Rpc(max_calls=max_calls, max_s=float(max_minutes) * 60.0)
    if getattr(rpc, "say", None) is None:
        rpc.say = say                                   # each 429, a code's first errors, an "rpc ·" line a minute
    if rpc.calls == 0 and hasattr(rpc, "last_tick"):
        rpc.t_start = rpc.clock()                       # the pace from the first call (the deadline stays)
        rpc.last_tick = (rpc.t_start, 0)
    seen = collections.Counter()                        # the structures printed this run (skeleton)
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
                                 show=say if probe else None, raw_keep=keep if probe else None, note=say, seen=seen)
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
        for f in ("versions", "undecodable", "errors", "flags", "nulls"):
            tot[f].update(summ[f])
        if summ["complete"]:
            tot["complete"] += 1
        else:
            tot["partial"][re.sub(r"\s*\d+", "", str(summ["why"]).split(":")[0]).strip() or "?"] += 1
        rep["coins"].append({k: summ[k] for k in ("mint", "symbol", "sigs", "txs", "trades", "pages", "calls",
                                                  "complete", "why", "seconds", "versions", "undecodable", "nulls",
                                                  "errors", "cap", "covered_to")})
        rep["pace"] = pace(rep["coins"], rpc, t_start, len(pick))
        if not probe and (is_done(summ, window_s, slack_s, max_tx) or
                          holes_final(summaries.get(m, []) + [summ], window_s, slack_s, max_tx)):
            done.add(m)                                 # the chain's count (chain_next): done in all the runs
        rep.update(done_total=usable(done), done_all=len(done), left=len(set(watched) - done))
        # every coin's line, in every run: the job's log is all a run can be read by (its artifacts may not be)
        hl = summ.get("hole")
        say("wallets · %d/%d coins: %s %s — %d signatures in the window (%d failed, never fetched), %d "
            "transactions (%s), %d trades, %d pages, %d calls in %.0f s, reserves chain %d of %d%s%s%s%s%s · %s" % (
                i + 1, len(pick), c["symbol"], m[:8], summ["sigs"], summ["failed_tx"],
                summ["txs"], _versions_text(summ["versions"]), summ["trades"], summ["pages"],
                summ["calls"], summ["seconds"], summ["chain"][0], summ["chain"][1], _nulls_text(summ["nulls"]),
                (" · errors %s" % _kv(summ["errors"])) if summ["errors"] else "",
                (" · undecodable: %s" % _kv(summ["undecodable"])) if summ["undecodable"] else "",
                "" if summ["complete"] else " · NOT COMPLETE: %s" % summ["why"] + _cap_text(summ),
                (" · first hole: %s at place %d of %d, signature %s, slot %s, curve %s" % (
                    hl["kind"], hl["pos"], summ["sigs"], hl["sig"], hl.get("slot"), c["curve"])) if hl else "",
                pace_text(rep["pace"])))
        if stop is not None:
            break
    rep["stopped"] = str(stop) if stop is not None else None
    rep["stopped_kind"] = type(stop).__name__ if stop is not None else None
    rep["rpc"] = rpc.stats()
    # the hole blobs dumped and the ones the bound left unprinted (_dump_bad): one bad coin or a decoder break
    rep["dumps"] = {"shown": seen["dumps"], "left_out": seen["dumps_left_out"], "max": DUMPS}
    if hasattr(rpc, "pace_line"):
        say("rpc · at the end: " + rpc.pace_line())
    for f in ("partial", "versions", "undecodable", "errors", "flags", "nulls"):
        tot[f] = dict(tot[f])
    rep["fetched"] = len(rep["coins"])
    rep["file"] = path
    rep["capped"] = sum(1 for c in rep["coins"] if str(c.get("why") or "").startswith("cap"))
    say(summary_text(rep))
    return rep


def pace(coins, rpc, t_start, picked):
    """How fast this run goes and where it ends (the time budget, not the calls, binds on the public node: 0.9
    getTransaction a second at its stated 10 a method in 10 s, 3.6 at --per-method 36 on a node that states nothing,
    fewer when one connection's latency binds): {"coins", "minutes",
    "coins_per_hour", "tx_per_coin" (getTransaction answers a coin, its pages besides), "calls_per_coin",
    "minutes_left", "projected" (the coins done when the deadline comes at this pace, at most the ones picked),
    "calls_per_s", "latency" (getTransaction's p50 / p90 / max), "limits" (per_method / per_ip now and lowest)}."""
    done = len(coins)
    mins = max(0.0, (rpc.clock() - t_start) / 60.0)
    calls = sum(c.get("calls") or 0 for c in coins)
    txs = sum(c.get("txs") or 0 for c in coins)
    left = max(0.0, (rpc.deadline - rpc.clock()) / 60.0) if rpc.deadline is not None else None
    per_h = done / (mins / 60.0) if mins > 0 else None
    proj = None
    if per_h is not None and left is not None:
        proj = int(min(picked, done + per_h * left / 60.0))
    lm = rpc.limiter
    la = rpc.latency("getTransaction") if hasattr(rpc, "latency") else {}
    per_m = lm.limit_for("getTransaction") if callable(getattr(lm, "limit_for", None)) else lm.per_method
    per_ip = lm.ip_limit() if callable(getattr(lm, "ip_limit", None)) else lm.per_ip
    return {"coins": done, "minutes": round(mins, 1), "coins_per_hour": rnd(per_h, 1),
            "tx_per_coin": rnd(txs / done, 1) if done else None, "calls_per_coin": rnd(calls / done, 1) if done else None,
            "minutes_left": rnd(left, 1), "projected": proj, "picked": picked,
            "calls_per_s": rnd(rpc.calls / (mins * 60.0), 2) if mins > 0 else None, "latency": la,
            "bound": rpc.bound("getTransaction") if hasattr(rpc, "bound") else None,
            "limits": [per_m, per_ip, min(per_m, getattr(lm, "low_method", lm.per_method)),
                       min(per_ip, getattr(lm, "low_ip", lm.per_ip))]}


def pace_text(p):
    if not p or not p.get("coins"):
        return "pace: -"
    la, lim, b = p.get("latency") or {}, p.get("limits"), p.get("bound")
    return ("pace %s coins/h, %s transactions a coin, %s calls a coin, %s calls/s, getTransaction mean %s s p50 %s s "
            "p90 %s s%s, limits %s per 10 s, %s min left: about %s of %d coins by the deadline" % (
                "-" if p["coins_per_hour"] is None else "%.0f" % p["coins_per_hour"], p["tx_per_coin"],
                p.get("calls_per_coin"), "-" if p.get("calls_per_s") is None else "%.2f" % p["calls_per_s"],
                _g(la.get("mean")), _g(la.get("p50")), _g(la.get("p90")),
                (" (%s: one connection %.1f/s, the limiter %.1f/s now)" % (b["verdict"], b["one"], b["allowed"]))
                if b else "", ("%d/%d (lowest %d/%d)" % tuple(lim)) if lim else "-",
                "-" if p["minutes_left"] is None else "%.0f" % p["minutes_left"],
                "-" if p["projected"] is None else p["projected"], p["picked"]))


def _cap_text(summ):
    """A capped coin's line: how far the chain covers it (the study continues it on the tapes from there)."""
    c = summ.get("cap")
    if not c:
        return ""
    t0 = num(summ.get("t0")) or 0.0
    return " (the cap's second %s, +%d read to its end%s; covered to %s; %d that did not fail not read)" % (
        "%+.0f s" % (c["t"] - t0) if num(c.get("t")) is not None else "?", c.get("rest", 0),
        "" if c.get("whole") else ": over the bound, that second dropped whole",
        "%+.0f s" % (summ["covered_to"] - t0) if num(summ.get("covered_to")) is not None else "?", c.get("unread", 0))


def _kv(d):
    return ", ".join("%s %s" % kv for kv in sorted((d or {}).items(), key=lambda kv: str(kv[0])))


def _versions_text(v):
    """{"0": 3, "1": 9, "legacy": 1, "-": 2} -> "v0 3, v1 9, legacy 1, no answer 2"."""
    names = {"legacy": "legacy", "none": "no version", "-": "no answer", "?": "version ?", "odd": "odd version"}
    return ", ".join("%s %d" % (names.get(k, "v" + k), n) for k, n in sorted((v or {}).items(),
                                                                         key=lambda kv: str(kv[0]))) or "-"


def _nulls_text(n, always=False):
    """A coin's or the run's nulls: asked again, recovered, still missing, not asked again (the budget came first)."""
    n = n or {}
    if not n.get("asked_again") and not always:
        return ""
    return " · nulls: %d asked again, %d recovered, %d still missing, %d not asked again" % (
        n.get("asked_again", 0), n.get("recovered", 0), n.get("still_missing", 0), n.get("not_asked", 0))


def summary_text(rep):
    tot = rep["totals"]
    dm = rep.get("dumps") or {}                         # _dump_bad's count: shown, and left out by the DUMPS bound
    st = rep.get("settings") or {}
    tk, pa = tot["tx_kinds"], tot["paths"]
    ch = tot["chain"]
    r = rep.get("rpc") or {}
    vs = r.get("version_switch")
    return ("wallets · %d of %d picked coins fetched: %d complete%s · %d transactions: %d with a trade, %d without "
            "one, %d failed, %d undecodable, %d missing · versions %s · %d trades: event_log %d, event_cpi %d (its "
            "tag in little-endian bytes %d, in the hash's order %d), fallback %d · "
            "reserves chain %s · %d fake events from other programs ignored%s%s%s%s%s · %d RPC calls (%s), answers "
            "%s, %d retries, 429 slowed the limiter %d times (%d x 429, raised %d times; limits now %s/%s, lowest "
            "%s/%s) · maxSupportedTransactionVersion %s%s%s" % (
                rep["fetched"], rep["picked"], tot["complete"],
                (" (not complete: %s)" % ", ".join("%s %d" % kv for kv in sorted(tot["partial"].items())))
                if tot["partial"] else "", sum(tk.values()), tk["trade"], tk["no_trade"], tk["failed"],
                tk["undecodable"], tk["missing"], _versions_text(tot.get("versions")), tot["trades"], pa["event_log"],
                pa["event_cpi"], tot["cpi_tags"]["le"], tot["cpi_tags"]["sha"], pa["fallback"],
                ("%d of %d (%.1f %%)" % (ch[0], ch[1], 100.0 * ch[0] / ch[1])) if ch[1] else "-",
                tot["foreign"], (" · %d logs truncated" % tot["truncated"]) if tot["truncated"] else "",
                (" · undecodable: %s" % _kv(tot.get("undecodable"))) if tot.get("undecodable") else "",
                _nulls_text(tot.get("nulls"), always=True),
                (" · JSON-RPC errors %s" % _kv(tot.get("errors"))) if tot.get("errors") else "",
                (" · shape notes %s" % _kv(tot.get("flags"))) if tot.get("flags") else "",
                r.get("calls", 0), _kv(r.get("by_method")), _kv(r.get("answers")) or "-", r.get("retries", 0),
                r.get("slowed", 0), r.get("n429", 0), r.get("raised", 0), r.get("per_method", "-"),
                r.get("per_ip", "-"), r.get("lowest_per_method", "-"), r.get("lowest_per_ip", "-"),
                r.get("tx_version", "-"), (" (switched from %s by the node's -32015)" % vs[0]) if vs else "",
                (" · STOPPED: %s" % rep["stopped"]) if rep.get("stopped") else "")) + (
        " · %s" % pace_text(rep.get("pace")) if rep.get("pace") else "") + (
        " · %d coins cut by the cap of %s transactions" % (rep.get("capped", 0), rep["settings"].get("max_tx"))
        if rep.get("capped") else "") + (
        " · %d coins done in the runs' trades that the study can still use (created since %s: the tapes' %d h less "
        "%g h for each of the chain's %d runs still to go; the chain's target %s; %s done in all the runs' trades), "
        "%d watched coins not yet" % (
            rep["done_total"], st.get("keep_from", "?"), TAPES_KEEP_H, RUN_H,
            max(0, min(_int_or(st.get("runs"), 1), RUNS_CAP) - 1), rep.get("target"), rep.get("done_all", "?"),
            rep.get("left", 0)) if rep.get("done_total") is not None else "") + (
        " · the node states: %s" % r["stated_text"] if r.get("stated_text") else "") + (
        " · %d hole blobs dumped, %d more left out (DUMPS %d a run)" % (dm.get("shown", 0), dm.get("left_out", 0),
                                                                        DUMPS)
        if dm.get("shown") or dm.get("left_out") else "")


def fetch_markdown(rep):
    out = ["## Wallets (memebot/wallets.py fetch)", ""]
    out.append(summary_text(rep).replace("|", "\\|"))
    out.append("")
    out.append("Coins picked uniformly at random from the tapes' watched coins (seed %s), never by outcome; window "
               "%g s after each create." % (rep["settings"]["seed"], rep["settings"]["window_s"]))
    return "\n".join(out) + "\n\n"


# ---------------------------------------------------------------- explain: one transaction, byte by byte

WSOL = "So11111111111111111111111111111111111111112"
SPEC_KEYS = ("sig", "curve", "slot", "prefix", "mint")


def parse_spec(text):
    """The workflow's explain input, "sig=SIG [mint=MINT]" or "curve=CURVE slot=SLOT [prefix=P] [mint=MINT]" (spaces
    or commas between) -> {key: value}; ValueError for anything else (an unknown key, a key or signature that is not
    base58 of its length, a slot that is not a number): the text never reaches a shell."""
    out = {}
    for tok in re.split(r"[\s,]+", str(text or "").strip()):
        if not tok:
            continue
        k, eq, v = tok.partition("=")
        k = k.strip().lower()
        if not eq or k not in SPEC_KEYS or k in out:
            raise ValueError("explain: %r is not one of %s=VALUE (each once)" % (tok[:40], "/".join(SPEC_KEYS)))
        v = v.strip()
        raw = b58decode(v) if k != "slot" else None
        if k == "slot":
            if not v.isdigit() or len(v) > 12:
                raise ValueError("explain: slot=%r is not a slot number" % v[:20])
            v = int(v)
        elif k == "prefix":
            if not v or len(v) > 88 or raw is None:
                raise ValueError("explain: prefix=%r is not the start of a base58 signature" % v[:20])
        elif k == "sig":
            if raw is None or len(raw) != 64:
                raise ValueError("explain: sig=%r is not a base58 signature (64 bytes)" % v[:20])
        elif raw is None or len(raw) != 32:
            raise ValueError("explain: %s=%r is not a base58 key (32 bytes)" % (k, v[:20]))
        out[k] = v
    if "sig" not in out and not ("curve" in out and "slot" in out):
        raise ValueError("explain: give sig=SIGNATURE, or curve=CURVE slot=SLOT [prefix=P]")
    return out


def _blob_line(n, where, raw, extra=""):
    """explain's line for one blob: where it is, its length, its tag, as a TradeEvent (the check; the fields as read
    at the documented offsets), its first HEX_BYTES bytes."""
    tag = EVENT_CPI_TAGS.get(raw[:8])
    body = raw[8:] if tag else raw
    ev = ""
    if body[:8] == TRADE_DISC:
        chk = event_check(body)
        f = event_fields(body)
        ev = " · TradeEvent: %s · fields as read: %s" % (
            "parses" if chk is None else "DOES NOT PARSE: " + chk,
            ", ".join("%s %s" % (k, f[k]) for k in ("mint", "sol", "tok", "is_buy_byte", "user", "ts", "vsol", "vtok",
                                                     "rsol", "rtok", "bytes_after") if k in f))
    return "explain · %d · %s%s · %d bytes%s · head %s%s · hex %s" % (
        n, where, extra, len(raw), " · event-CPI tag (%s)" % tag if tag else "", body[:8].hex(), ev, hexdump(raw))


def explain_tx(tx, sig, mint=None):
    """One getTransaction answer, explained -> the lines: the transaction (slot, time, version, fee, error), the
    decoder's verdict for the mint (for every TradeEvent's mint and every token balance's mint when none is given),
    the skeleton, every top-level and inner instruction of the pump.fun program (or of a program index past the
    keys) and every "Program data:" blob (with the program running when it was printed) in hex (HEX_BYTES each,
    EXPLAIN_BLOBS in all), the log (EXPLAIN_LOGS lines, the data lines shown above) and the mint's token balances."""
    if not isinstance(tx, dict):
        return ["explain · %s: no transaction (%s)" % (sig, "null: the node does not have it" if tx is None else
                                                       _shape(tx))]
    meta = _dict(tx.get("meta"))
    msg = _dict(_dict(tx.get("transaction")).get("message"))
    keys = account_keys(tx)
    lines = ["explain · %s · slot %s · blockTime %s (%s) · version %s · fee %s · err %s · %d account keys" % (
        sig, tx.get("slot"), tx.get("blockTime"), iso(num(tx.get("blockTime"))) or "?", version_key(tx),
        meta.get("fee"), json.dumps(meta.get("err"))[:200], len(keys))]
    blobs = []                                          # (where, raw bytes)
    for i, ins in enumerate(_list(msg.get("instructions"))):
        ins = _dict(ins)
        pid = _program(ins, keys)
        raw = b58decode(ins.get("data")) if isinstance(ins.get("data"), str) else None
        if pid in (PUMP_PROGRAM, None) and raw is not None:
            blobs.append(("top-level instruction %d to %s" % (i, "pump.fun" if pid else "a program index past the "
                                                                                        "keys"), raw))
    groups = sorted([g for g in _list(meta.get("innerInstructions")) if isinstance(g, dict)],
                    key=lambda g: num(g.get("index")) if num(g.get("index")) is not None else 1e18)
    for g in groups:
        for j, ins in enumerate(_list(g.get("instructions"))):
            ins = _dict(ins)
            pid = _program(ins, keys)
            if pid not in (PUMP_PROGRAM, None):
                continue
            raw = b58decode(ins.get("data")) if isinstance(ins.get("data"), str) else None
            where = "inner instruction %s.%d (stack %s) to %s" % (g.get("index"), j, ins.get("stackHeight"),
                                                                 "pump.fun" if pid else "a program index past the keys")
            if raw is None:
                lines.append("explain · %s: data not base58 (%s)" % (where, type(ins.get("data")).__name__))
                continue
            blobs.append((where, raw))
    stack, logs = [], []
    for line in _list(meta.get("logMessages")):
        if not isinstance(line, str):
            continue
        m = LOG_INVOKE.match(line)
        if m:
            stack.append(m.group(1))
        else:
            m = LOG_DONE.match(line)
            if m and m.group(1) in stack:
                while stack and stack.pop() != m.group(1):
                    pass
        if line.startswith("Program data: "):
            for chunk in line[len("Program data: "):].split():
                raw = b64decode(chunk)
                run = stack[-1] if stack else None
                if raw is not None:
                    blobs.append(("Program data while %s ran" % ("pump.fun" if run == PUMP_PROGRAM else
                                                                 (run or "no program")), raw))
            continue
        logs.append(line)
    mints = [mint] if mint else []
    if not mints:
        for _, raw in blobs:
            body = raw[8:] if raw[:8] in EVENT_CPI_TAGS else raw
            mm = _mint_of(body)
            if mm and mm not in mints:
                mints.append(mm)
        for b in _list(meta.get("preTokenBalances")) + _list(meta.get("postTokenBalances")):
            mm = _dict(b).get("mint")
            if isinstance(mm, str) and mm != WSOL and mm not in mints:
                mints.append(mm)
    first = None
    for mm in mints[:5]:
        d = decode_tx(tx, mm)
        first = first or d
        lines.append("explain · the decoder, as a trade of mint %s: %s%s · %d trades%s" % (
            mm, d["kind"], " (%s)" % d["why"] if d["why"] else "", len(d["trades"]),
            " · its %d blobs that do not parse are shown below" % len(d["bad"]) if d["bad"] else ""))
        for t in d["trades"]:
            lines.append("explain ·   %s %s %s %.9f SOL %s tokens · after: vsol %s vtok %s rsol %s%s" % (
                t["path"], "BUY" if t["buy"] else "SELL", t["wallet"], t["sol"], "{:,.6f}".format(t["tokens"]),
                _g(t["vsol"]), _g(t["vtok"]), _g(t["rsol"]), " · completes the curve" if t["x"] else ""))
        for mo in ("pre", "post"):
            bal = ["%s %s" % (_dict(b).get("owner"), _dict(_dict(b).get("uiTokenAmount")).get("amount"))
                   for b in _list(meta.get(mo + "TokenBalances")) if _dict(b).get("mint") == mm]
            lines.append("explain ·   %sTokenBalances of the mint (owner amount): %s" % (mo, "; ".join(bal) or "none"))
    if not mints:
        lines.append("explain · no mint: no TradeEvent and no token balance in it")
    lines.append("explain · " + skeleton(tx, first))
    for n, (where, raw) in enumerate(blobs[:EXPLAIN_BLOBS]):
        lines.append(_blob_line(n + 1, where, raw))
    if len(blobs) > EXPLAIN_BLOBS:
        lines.append("explain · %d more blobs not shown (EXPLAIN_BLOBS %d)" % (len(blobs) - EXPLAIN_BLOBS,
                                                                                 EXPLAIN_BLOBS))
    for line in logs[:EXPLAIN_LOGS]:
        lines.append("explain · log: " + line[:300])
    if len(logs) > EXPLAIN_LOGS:
        lines.append("explain · %d more log lines not shown" % (len(logs) - EXPLAIN_LOGS))
    return lines


def find_in_slot(rpc, curve, slot, prefix=None, max_pages=EXPLAIN_PAGES, say=None):
    """The curve's signatures in `slot` (those starting with `prefix` when given) -> (entries, pages read). Paged
    backwards from a block just after the slot when the node has one (getBlock of slot + 1 .. + 4 with
    transactionDetails "signatures": `before` takes any signature, the node pages from its slot), else from now;
    never past the slot (a page whose oldest entry is older ends it, as does the history's start), max_pages
    pages at most."""
    before = None
    for sl in range(int(slot) + 1, int(slot) + 5):
        try:
            blk = rpc.call("getBlock", [sl, {"transactionDetails": "signatures", "rewards": False,
                                             "maxSupportedTransactionVersion": getattr(rpc, "tx_version", TX_VERSION),
                                             "commitment": "confirmed"}])
        except RpcError:
            continue                                    # a skipped slot: the next one
        before = next((x for x in _list(_dict(blk).get("signatures")) if isinstance(x, str) and b58decode(x)), None)
        if before:
            break
    jumped = before is not None
    found, pages = [], 0
    while pages < max_pages:
        opts = {"limit": PAGE_LIMIT, "commitment": "confirmed"}
        if before:
            opts["before"] = before
        page = rpc.call("getSignaturesForAddress", [curve, opts])
        pages += 1
        page = [e for e in _list(page) if isinstance(e, dict) and isinstance(e.get("signature"), str)]
        for e in page:
            if e.get("slot") == slot and (not prefix or e["signature"].startswith(prefix)):
                found.append(e)
        if not page or len(page) < PAGE_LIMIT or not _int(page[-1].get("slot")) or page[-1]["slot"] < slot:
            break
        before = page[-1]["signature"]
    if say is not None:
        say("explain · %d signatures of curve %s in slot %s%s (%d pages%s)" % (
            len(found), curve, slot, " starting %s" % prefix if prefix else "", pages,
            ", from a block just after the slot" if jumped else ", from now"))
    return found, pages


def explain(rpc, sig=None, mint=None, curve=None, slot=None, prefix=None, say=_print, max_pages=EXPLAIN_PAGES,
            max_sigs=EXPLAIN_SIGS, encoding="json"):
    """wallets.py explain: one transaction (sig) or the curve's in a slot (curve, slot, prefix) read again and shown
    (explain_tx) -> 0, or 1 when none was found or read. One getTransaction each, with the fetch's own options
    (maxSupportedTransactionVersion, "confirmed"; a -32015 naming a higher version switches once and asks again)."""
    sigs = [sig] if sig else []
    if not sigs:
        found, _ = find_in_slot(rpc, curve, slot, prefix, max_pages, say)
        sigs = [e["signature"] for e in found][:max_sigs]
        if not sigs:
            return 1
    code = 0
    for sg in sigs:
        tx, err = None, None
        for again in (False, True):
            try:
                tx, err = rpc.call("getTransaction", [sg, {"encoding": encoding, "commitment": "confirmed",
                                                           "maxSupportedTransactionVersion":
                                                               getattr(rpc, "tx_version", TX_VERSION)}]), None
                break
            except RpcError as ex:
                err = ex
                if again or getattr(ex, "code", None) != VERSION_NOT_SUPPORTED or not _switch_version(rpc, ex, say,
                                                                                                         sg):
                    break
        if err is not None:
            say("explain · %s: the node answered %s" % (sg, err))
            code = 1
            continue
        for line in explain_tx(tx, sg, mint):
            say(line)
        code = code if tx is not None else 1
    return code


def chain_next(rep, runs):
    """The workflow's chain: this run's report (wallets.json; None when it cannot be read) and its runs input ->
    (the next run's runs, 0 for none, why). Never past RUNS_CAP runs; none after the last one, after a probe, after
    a fetch the node stopped (Blocked: 401 / 403, a 429 streak, 60 x 429 in 5 minutes: never hammered from a new
    job), when nothing was left to fetch or the coins done in the runs' trades that the study can still use (the
    report's done_total: created within the tapes' 14 days, less the chain's remaining runs; fetch) reached
    max_coins (the target); a report that cannot be read chains anyway (the fetch step succeeded: it ran)."""
    try:
        n = int(str(runs).strip())
    except ValueError:
        return 0, "runs %r is not a number: no next run" % (runs,)
    n = min(n, RUNS_CAP)
    if n <= 1:
        return 0, "the last run of the chain (runs %d)" % n
    if not isinstance(rep, dict):
        return n - 1, "the report could not be read: chained anyway"
    st = _dict(rep.get("settings"))
    if st.get("probe"):
        return 0, "a probe never chains"
    if rep.get("stopped_kind") == "Blocked":
        return 0, "the node stopped the fetch (%s): no next run" % str(rep.get("stopped"))[:200]
    if rep.get("stopped") == "nothing to fetch" or rep.get("left") == 0:
        return 0, "no watched coin left to fetch"
    done, target = rep.get("done_total"), rep.get("target", st.get("max_coins"))
    if isinstance(done, int) and isinstance(target, int) and done >= target:
        return 0, "%d coins done in the runs' trades that the study can still use: the target of %d is reached" % (
            done, target)
    return n - 1, "%s coins done of %s, %s watched coins not yet" % (done if done is not None else "?",
                                                                     target if target is not None else "?",
                                                                     rep.get("left", "?"))


# ---------------------------------------------------------------- pull: the earlier runs' trades

TRADES_RE = re.compile(r"^trades-(\d+)(?:-(\d+))?$")
PREFIXES = ("trades", "copystudy")                    # pull's artifacts: the trades, or the earlier studies (their looks)


def artifact_re(prefix):
    return TRADES_RE if prefix == "trades" else re.compile(r"^%s-(\d+)(?:-(\d+))?$" % re.escape(prefix))


def pull(api, repo, out, workflow="wallets.yml", branch=None, say=print, warn=None, skip_run=None, prefix="trades"):
    """The artifacts <prefix>-<run id> of --workflow's own runs (prefix "trades": the trades; "copystudy": the earlier
    studies' reports, each one a look at held-out data for copystudy.py --looks), each into OUT/<run id>/ (one
    already there is kept: it was pulled before; a re-run attempt pulls its own run's first trades too and goes on
    from them, its upload then replacing trades-<run id> with both). The reports are copystudy-<run id>-<attempt>
    (the review's ops/R5-4), each into OUT/<run id>-<attempt>/ and kept next to the earlier attempt's: a re-run
    attempt that studies again is one more look, and the one its first attempt published must stay counted (an older
    copystudy-<run id> goes into OUT/<run id>/ as before). Only the workflow's workflow_dispatch / schedule runs of
    this repository on its default branch (fetch_tapes.not_the_bot), any branch with branch "*". -> the manifest."""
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

    def cut_short(msg):                                 # a listing stopped after its page bound: some not seen
        man["truncated"] = msg
        warn(msg)

    for a in api.pages("/repos/%s/actions/artifacts" % repo, "artifacts", warn=cut_short):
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


def main(argv=None, rpc=None, api=None, now=None, say=_print):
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
    f.add_argument("--max-tx", default=str(DEFAULTS["max_tx"]),
                   help="transactions that did not fail per coin at most, the oldest first, and the rest of the last "
                        "one's second (a busier coin is cut there: 'cap', final)")
    f.add_argument("--max-pages", default="100")
    f.add_argument("--per-ip", default="60", help="calls in any 10 s at most (the public node allows about 100)")
    f.add_argument("--per-method", default="36", help="calls of one method in any 10 s at most (a node that states "
                                                      "its own limit in x-ratelimit-method-limit is met at that "
                                                      "less 1: the public node's 10)")
    f.add_argument("--min-gap-s", default="0.1")
    f.add_argument("--floor", default="8", help="a 429 never cuts a limit under this many calls in 10 s")
    f.add_argument("--tx-version", default=str(TX_VERSION), help="getTransaction's maxSupportedTransactionVersion "
                                                                 "(1: v1, v0 and legacy; a -32015 naming a higher "
                                                                 "one switches to it once)")
    f.add_argument("--timeout-s", default="30")
    f.add_argument("--runs", default="1", help="the chain's runs input (this run and the ones still to go): the "
                                                "report's done_total counts only the coins the final study can use")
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
                                                                         "copystudy-<run id>-<attempt> (the earlier "
                                                                         "looks, one an attempt)")
    p.add_argument("--strict", action="store_true", help="exit 1 when anything was not read (the listing, a run, a "
                                                         "download, a listing cut at its page bound): the looks, "
                                                         "whose count the study's Bonferroni bound needs whole")
    e = sub.add_parser("explain", help="one transaction read again and shown byte by byte (the decoder's verdict, "
                                       "the skeleton, every pump.fun instruction and Program data blob in hex)")
    e.add_argument("--sig", help="the transaction's signature")
    e.add_argument("--mint", help="the coin (default: every TradeEvent's and token balance's mint in it)")
    e.add_argument("--curve", help="the coin's bonding curve: with --slot, its transactions in that slot")
    e.add_argument("--slot")
    e.add_argument("--sig-prefix", help="with --curve --slot: only the signatures that start so")
    e.add_argument("--spec", help='the workflow\'s input: "sig=SIG [mint=M]" or "curve=C slot=S [prefix=P] [mint=M]"')
    e.add_argument("--rpc", default=PUBLIC_RPC)
    e.add_argument("--tx-version", default=str(TX_VERSION))
    e.add_argument("--encoding", choices=("json", "jsonParsed"), default="json")
    e.add_argument("--max-pages", default=str(EXPLAIN_PAGES))
    e.add_argument("--max-sigs", default=str(EXPLAIN_SIGS))
    e.add_argument("--max-calls", default="60")
    c = sub.add_parser("chain", help="the workflow's chain: the next run's runs from this run's report (0: none)")
    c.add_argument("--report", required=True, help="this run's fetch report (wallets.json)")
    c.add_argument("--runs", required=True, help="this run's runs input (capped at %d)" % RUNS_CAP)
    c.add_argument("--github-output", help="append next=N here ($GITHUB_OUTPUT)")
    a = ap.parse_args(argv)
    for k in ("MEMEBOT_LIVE", "MEMEBOT_FEEDS", "MEMEBOT_REC"):    # never online as the bot, never a tape of its own
        os.environ[k] = "0"
    gha = os.environ.get("GITHUB_ACTIONS") == "true"
    if a.cmd == "chain":
        try:
            with open(a.report, encoding="utf-8") as fh:
                rep = json.load(fh)
        except (OSError, ValueError):
            rep = None
        n, why = chain_next(rep, a.runs)
        say("wallets · chain: %s -> %s" % (why, "the next run with runs %d" % n if n else "no next run"))
        if a.github_output:
            with open(a.github_output, "a", encoding="utf-8") as fh:
                fh.write("next=%d\n" % n)
        return 0
    if a.cmd == "explain":
        spec = {}
        try:
            spec = parse_spec(a.spec) if a.spec else {}
        except ValueError as ex:
            ap.error(str(ex))
        sig, mint = spec.get("sig", a.sig), spec.get("mint", a.mint)
        curve, prefix = spec.get("curve", a.curve), spec.get("prefix", a.sig_prefix)
        slot = spec.get("slot", _pos(ap, "slot", a.slot, int) if a.slot is not None else None)
        for name, v, n in (("sig", sig, 64), ("mint", mint, 32), ("curve", curve, 32)):
            if v is not None and (b58decode(v) is None or len(b58decode(v)) != n):
                ap.error("--%s: not a base58 %s" % (name, "signature" if n == 64 else "key"))
        if not sig and not (curve and slot is not None):
            ap.error("explain needs --sig, or --curve and --slot (or --spec)")
        txv = _pos(ap, "tx-version", a.tx_version, int, 0)
        rpc = rpc or Rpc(a.rpc, max_calls=_pos(ap, "max-calls", a.max_calls, int, 1), max_s=600.0, tx_version=txv)
        if getattr(rpc, "say", None) is None:
            rpc.say = say
        try:
            return explain(rpc, sig, mint, curve, slot, prefix, say=say,
                           max_pages=_pos(ap, "max-pages", a.max_pages, int, 1),
                           max_sigs=_pos(ap, "max-sigs", a.max_sigs, int, 1), encoding=a.encoding)
        except (Budget, Blocked, RpcError) as ex:
            say(("::warning::" if gha else "warning: ") + "explain stopped: %s: %s" % (type(ex).__name__, ex))
            return 1
    if a.cmd == "pull":
        if not a.repo or not re.match(r"^[\w.-]+/[\w.-]+$", a.repo):
            ap.error("--repo OWNER/NAME (or $GITHUB_REPOSITORY) is needed (got %r)" % a.repo)
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if api is None and not token:
            ap.error("no token: set GH_TOKEN (in the workflow: ${{ github.token }} with permissions actions: read)")
        api = api or fetch_tapes.Api(token, a.api)
        try:
            man = pull(api, a.repo, a.out, a.workflow, a.branch, say=say,
                       warn=lambda m: say(("::warning::" if gha else "warning: ") + m),
                       skip_run=a.skip_run if a.skip_run and str(a.skip_run).isdigit() else None, prefix=a.prefix)
        except fetch_tapes.ApiError as e:
            say(("::warning::" if gha else "warning: ") + "the earlier %s artifacts could not be listed (%s): this "
                "run starts from none" % (a.prefix, e))
            man = {"error": str(e)}
        if a.manifest:
            with open(a.manifest, "w", encoding="utf-8") as fh:
                json.dump(man, fh, indent=1)
        # --strict (the looks, the review's ops/R5-2): a pull that missed any of them fails, so the workflow never
        # studies with fewer earlier looks than there were (a smaller Bonferroni M: anti-conservative)
        lost = man.get("error") or man.get("failed") or man.get("truncated")
        if a.strict and lost:
            say(("::error::" if gha else "error: ") + "not every %s artifact was read (%s): --strict" % (
                a.prefix, man.get("error") or man.get("truncated") or "; ".join(man["failed"])[:300]))
            return 1
        return 0
    window = _pos(ap, "window-s", a.window_s, float, 1.0)
    txv = _pos(ap, "tx-version", a.tx_version, int, 0)
    if txv > 255:
        ap.error("--tx-version is 0 to 255 (got %r)" % a.tx_version)
    rpc = rpc or Rpc(a.rpc, max_calls=_pos(ap, "max-calls", a.max_calls, int, 1),
                     max_s=_pos(ap, "max-minutes", a.max_minutes, float, 0.1) * 60.0,
                     limiter=RateLimiter(_pos(ap, "per-ip", a.per_ip, int, 1), _pos(ap, "per-method", a.per_method,
                                                                                     int, 1),
                                         min_gap=_pos(ap, "min-gap-s", a.min_gap_s),
                                         floor=_pos(ap, "floor", a.floor, int, 1)),
                     timeout_s=_pos(ap, "timeout-s", a.timeout_s, float, 1.0), tx_version=txv)
    # an odd runs input never fails the fetch: the chain step judges it (chain_next: no next run), here the last run
    runs = int(str(a.runs).strip()) if str(a.runs).strip().isdigit() else 1
    rep = fetch(a.tapes, a.out, window, _pos(ap, "max-coins", a.max_coins, int),
                _pos(ap, "seed", a.seed, int, -2 ** 62), _pos(ap, "max-minutes", a.max_minutes, float, 0.1),
                _pos(ap, "max-calls", a.max_calls, int, 1),
                _pos(ap, "probe", a.probe, int), rpc, a.tag, now=now, say=say,
                slack_s=_pos(ap, "slack-s", a.slack_s), max_tx=_pos(ap, "max-tx", a.max_tx, int, 1),
                max_pages=_pos(ap, "max-pages", a.max_pages, int, 1), encoding=a.encoding, runs=runs)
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
