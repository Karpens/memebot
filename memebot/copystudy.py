#!/usr/bin/env python3
"""Meme Bot COPY STUDY: on held-out coins, does copying the buys of wallets that did well on earlier coins beat the
real costs, when we can only copy AFTER we see their buy? Judged on the chain's own trades (memebot/wallets.py),
never on a leaderboard's word.

    python3 memebot/copystudy.py --trades DIR [--tapes DIR] [--split 0.7] [--embargo-s 900] [--latency-s 1.5]
                                 [--min-delay-s 2] [--min-buys 5] [--balance 85] [--order-usd X] [--min-trades 15]
                                 [--ks 5,20,100] [--seed 7] [--boot 2000] [--random-sets 200] [--config FILE]
                                 [--looks DIR] [--max-tx 200] [--out copystudy.json] [--md SUMMARY.md]

WHY: the owner's TikTok showed a memecoin app's "Weekly Top Trades": wallets that made a lot on new coins. A
leaderboard is the past seen with hindsight; the question here is the forward one, after the costs and our delay.

WHAT IT READS: --trades, a folder of wallets.py's trades files (every run's, the pulled artifacts' too: a coin
fetched twice is one coin, its best summary and that run's trades, deduped by signature and place; a --probe run's
coins never count), and --tapes (optional), the
bot's tapes through wallets.tape_coins() (study.py's universe, streamed: the create lines, their runs' settings,
SOL's price from the "sol" / "hb" lines through study.Market). A coin's create time t0 and its creator are the
tape's when it is on the tapes, else the trades summary's own copy of them; SOL's price is the tape's, else the
summary's, else study's default (said). And, from the same tapes, a second pass (tape_lines) for the coins cut short:
their mint's "c" / "gap" / "end" lines only (THE CURVE's tape continuation; the heartbeats' holes are study.Market's
from the first pass).

THE CURVE: every trade the chain recorded in the coin's window carries the curve's reserves AFTER it, so a coin's
curve is known trade by trade (finer than the bot's 1 s poll). The trades of one slot are put in the order their
reserves chain (the real SOL before a trade + its SOL = after it; else as the signature list had them); blockTime is
whole seconds, so a second's slots are spread 0.4 s apart (a slot is about 400 ms) and the trades of one slot 1 ms
apart: a monotone clock, never past the next second. The coin is a study.CoinView look-alike (Chain), so
study.simulate fills and exits on it with the engine's own maths; its "end" is the window's end (or covered_to,
where a fetch stopped short, or the first trade with no reserves of its own: wallets.py's balances fallback, whose
curve after it is unknown, so nothing fills or exits past it): a copy still open there is sold on the last state and
counted as "window end". On a coin that ran its planned window that state IS the curve's then and the end a time a
copier could choose: exact. On a coin cut short the end is the data's (and the cuts hit busy coins more often): blind,
at x0.7 pessimistic, under the blind_share gate.
  THE TAPE CONTINUATION (--tapes): wallets.py's --max-tx cap ("cap: N transactions", final) cuts a busy coin after
its first N transactions, often seconds in, so without more its copies would end blind at covered_to and fail the
blind gate. A coin cut short at covered_to (the cap, a budget, a hole: any cut but a trade with no reserves, whose
curve the chain's own later trades and the tape would both describe) is continued past it on the bot's own TAPE of
that mint (memebot/recorder.py: the "c" readings, change-only while watched, every 0.5-1 s): what the live bot itself
saw, so an exit on it is one a live copier could take. JOINED BY SLOT, never by clock: the tape's readings whose slot
is greater than the chain's last trade's (at an equal slot the chain's own trades already describe it; a reading is
the state at the END of its slot or later). Each is placed on the chain's clock at its slot: the chain's last trade's
(slot, time) plus SECONDS A SLOT x the slots since, where seconds a slot is a least-squares fit of the coin's own
tape readings' t (the poll's answer, to the microsecond) against their slots (at least FIT_MIN_N readings over
FIT_MIN_SLOTS slots, inside FIT_SLOT_S; else 0.4 s). Why the fit and not 0.4 s: a slot is about 0.4 s on average,
not exactly (it moves with the network's load and its skipped slots), and 5 % off over the 500 s a coin cut at 100 s
still has to run is 25 s, the whole of H30; the tape has hundreds of readings over minutes, the cut chain often a few
seconds of whole-second blockTimes. Why
anchored at the chain's last trade: the slot join is exact there, and no reading can land before it. A reading
whose placed time is not after covered_to is put 1 ms after it (the chain knows every trade before covered_to, so a
change the tape shows past the chain's last slot came at covered_to or later), and the readings stay in order 1 ms
apart at least. The lines without a slot (an "end", a "gap", a heartbeat's hole) are placed by the tape's clock less
its lead over the chain's: the median over the coin's readings of t less its slot's placed time. The bot's own way
with the readings: an older slot than the last one is left out (the poll and the socket race), an odd one (its "o",
or newpairs.curve_sane says no: the bot never priced, filled or exited on it) is skipped and counted, the same state
again adds nothing; x 1 (a completion newpairs.complete_flag believes: a migration's withdrawn reserves keep the
state before) or an "end" line "complete" ends the curve there as a completion (the x0.85 gate). The tape's
coverage, study.py's rules: from its last reading inside the chain's coverage (the tape must have been watching at
the cut: the change-only promise needs a reading before the stretch it vouches for) to the first "end" line, "gap"
line (unknown until its next reading), or hole of the heartbeats (study.Market: lost lines where "lost" grew, the
poller's silences) after it, else to its last reading (a change-only tape says nothing after it); and never past
the planned window. No reading after the cut that changes the state while the tape still watches it: the curve
stayed, when the tape's last usable reading up to its coverage's end (and inside the planned window) agrees with the
chain's last state (under the cap the first reading that shows the chain's last trade often lands just past
covered_to; else the tape missed trades the chain saw: not continued). Past the tape's coverage the end is blind as
before; a coin whose tape covers it to its planned window's end is judged at that end as an uncut one. The copyable
buys stay the chain's alone (the tape has no wallets): only the buys inside covered_to, our fill on known curve (the
chain's or the tape's). On the tape part every fill and every sale is priced on the WORSE of the two readings around
the order (study.Sim's "join", study.fill_index: "at" before chain_end; from it on the last reading at or before the
order or the next one within a poll, a buy the dearer, a sale the cheaper): neither alone is the safe side on a
change-only poll. The one before is up to a poll stale, cheap under the buying pressure a copied buy comes in and
dear in a dump (optimistic at both ends of a pump-then-dump); the next one (study.py's own rule, fill "next") up to
a poll late, dear in a rise and cheap in a dump (optimistic for X1's take sold into a rise, +29.7 % against +20.9 %
on the whole coin in the tests, and for a fill in a dump). Without --tapes, or for a mint with no usable tape after
its cut, nothing changes: blind at covered_to. With --tapes, a coin created before the downloaded tapes start (their
first hour, or their earliest job's "start" line) is left out of both parts (counted, "created before the downloaded
tapes"): the trades pile up for 30 days across a chain of runs while the tapes are a sliding window kept 14 days, so
the coins whose tape is gone are always the oldest, all in the first part of the create-time split, and their cut
coins would be judged blind while the held-out ones are continued; the rule is by create time alone, the same for
every coin, outcome-blind (never only the cut ones: being cut depends on the coin's activity). The report counts the
cut coins continued and not by part.

COPYING A BUY: a buy is copyable when it comes at least --min-delay-s (2 s) after the create by the tape's clock and
by the chain's (before that the bot has not seen the coin's first curve reading: its feed and its poller), it is not
in the create's own slot (a bundle: never, whatever the clocks), not the coin's creator's (the create line's
"creator": excluded everywhere, counted), the curve after it is known (its own reserves), it is among the coin's
first N transactions (--max-tx, the fetch's cap: a coin read only under another cap is left out, wallets.fits_cap),
and our fill lands inside the window (the buy itself always inside the chain's covered_to; on a coin continued on its
tape, our fill may land on the tape part, on known curve). We see it at its own time and our order fills --latency-s
(1.5 s) later on the curve state of the last trade at or before our fill on the chain's part (exact: every trade is
recorded), on the dearer of the tape's two readings around it on the tape part (study.simulate with fill "join", THE
TAPE CONTINUATION; a sale there the cheaper), with our own impact and every cost
through bot.curve_buy_tokens / curve_sell_sol (study.Costs: pump.fun's curve_fee_pct 1.25 %, latency_slip_pct 1 % each
way, 0.001 SOL a order: about -9.2 % a round trip at an unchanged price for the study's $8.50 order at vsol 40 and SOL
$200, the fixed 0.001 SOL alone -4.6 %; the report's "costs" has it at the tapes' SOL price, Costs.round_trip). Our
order is not on the chain, so the trades after it are as they were (nobody reacted to us; our impact is paid through
the curve maths only).

THE EXITS (each a rule variant):
  WS      sell when the copied wallet makes its first sell of the coin after the copied buy (we see it at its time, our
          sale fills --latency-s later); a wallet that sold within our latency, before our fill, is followed out right
          after the fill: the sniper's round trip that copying cannot catch.
  H30 H60 H180 H300   sell everything that long after our fill (study.Hold).
  X1      the bot's scalp (study.exit_policies X1: +10 % take, -7 % stop on the cost basis, the 2 SOL dump, the 5 min
          time stop under +2 %, quiet 3 min).
  WS-10   WS with a -10 % stop on the curve price from our fill.
  Open at the window's end: sold on the last state, "window end".
  On a coin continued on its tape the holds, X1 and WS-10's stop run on the joined path (the chain's trades, then
  the tape's readings). The wallet's own sell cannot be seen past covered_to (the tape has no wallets): a WS or WS-10
  copy whose wallet had not sold by then is judged on the chain alone, BLIND at covered_to (x0.7, the blind_share
  gate), as without the tape; one whose wallet sold before covered_to may sell on the tape part (its sell + our
  latency). The lb ranking values what a wallet still held at covered_to on the chain's state, for the same reason
  (its later sells are not seen), never on the tape's.

THE COPIER'S BOOK (copier_book): a combination's copies are judged as a book the bot could hold, in the order of the
decisions: ONE copy a coin (the first selected wallet's copyable buy that filled; the later ones are left out and
counted) and at most config.json's max_open (8) open at once, first come first served. So n counts coins, and a hot
coin many selected wallets buy is one outcome, never twelve. The per-copy numbers of every copy are reported beside it.

WALLET SELECTION, on the FIRST PART only (the coins created in the first --split of the create-time range; study.py's
split with its embargo: the coins created in the last --embargo-s before the split are left out of both parts, so a
first-part coin's window never overlaps the held-out coins'). Eligible: a wallet with at least --min-buys (5) copyable
buys on at least that many distinct first-part coins. Two rankings:
  copy  by a SHRUNK MEAN of its copy P&L under the combination's exit, on COINS (each wallet's first copyable buy of
        each coin, n its coins: 25 buys into one pump are one outcome): the lower bound mean - 1.645 x SE, with the
        wallet's variance shrunk toward the pool's (k = --min-buys pseudo-trades at the pooled variance of every
        eligible wallet's copies under that exit: SE = sqrt(((n-1) s^2 + k s_pool^2) / (n - 1 + k) / n)). Why a lower
        bound and not a Bayesian shrink of the mean toward the base mean: the bound is study.py's own ranking score
        (one rule across the repository); it needs no between-wallet variance, which with heavy-tailed memecoin P&L
        and 5 to 20 buys a wallet is badly determined (under no skill its moment estimate is about 0 or below, and the
        shrink then pulls every wallet onto the base mean, ranking by noise); and it prefers a wallet proven on more
        buys at the same mean. Why the pooled variance: five buys can have a tiny spread by luck, and a raw bound
        would then put a lucky wallet first.
  lb    by the wallet's own realized P&L in SOL on the first part (every trade, copyable or not: sells and the window-
        end value of what it still holds, pump.fun's fee on each side): the "Top Trades" leaderboard itself, the
        owner's idea taken literally. Eligible: --min-buys buys on as many coins.
  Top K (--ks: 5, 20, 100) of each ranking under each exit: one combination per (ranking, K, exit), 2 x 3 x 7 = 42.
HELD-OUT: every copyable buy of the selected wallets on the held-out coins is copied (nothing about the held-out
coins was looked at before), under the combination's exit: n, wins, mean, median, a bootstrap 95 % CI of the mean,
the Bonferroni lower bound across ALL the combinations tried (study.stats: z = NormalDist().inv_cdf(1 - 0.025 / M),
bound = mean - z x max(SE trade, SE hour), --boot resamples, seed --seed), the hours up, the mean with 2 s more
latency each way, the share of the trades per wallet (one wallet must not be the whole result), the window-end and
completed shares. Baselines: (1) copy EVERY wallet's copyable buys (the creators' left out); (2) a random set of the
same size from the same eligible pool, --random-sets draws: their mean and the share of draws at or above ours (does
choosing the wallets add anything?); (3) study's BASE-A, a random buy at the same age: each copied trade against a
random other held-out coin bought at the same age with the same exit (WS: held as long as the copy was), paired (a
null coin is bought only at an age before its covered_to, among its first N transactions: the copier's own rule, the
same for every coin; the tape part serves its fill and exits only); and the plain BASE-A rows (every held-out coin at
30 / 60 / 120 s: a plain fixed-age buy, not the copier's rule, so on a coin continued on its tape it may enter on the
tape part; descriptive, no gate reads them).
A combination PASSES only when, on its held-out book: n >= --min-trades on at least MIN_COINS (10) coins created in at
least MIN_HOURS (6) hours; mean > 0; the Bonferroni lower bound > 0 (none on fewer than 2 hours: the hour-cluster SE
is 0 on one); its first-part mean > 0; at most 10 % blind; its mean >= 0 with 2 s more latency each way; >= 0 with
every completion sold at x0.85; at least 2 of its wallets traded, the busiest at most 80 % of the trades (the COST
gates); AND the wallets did it (the SKILL gates): random wallet sets of the same size from the same pool did as well
in at most 5 % of the draws (--random-sets; none possible: no pass), its per-copy mean beats every wallet's, and the
paired difference against a random coin at the same age has a Bonferroni lower bound over 0. A combination that clears
the cost gates and fails a skill one "beats costs, but so does copying anyone: the market, not the wallets", never a
pass. The Bonferroni M counts every earlier look at held-out data (--looks: the earlier runs' reports; the same coins
judged the same way again is not a new look). The verdict names the ones that pass, or says "no copy rule beats costs
on held-out data" with the smallest edge the data could have shown (the best combination's z x SE: an edge under it
reads as no pass), the coins dropped or cut short by reason, and windows of different lengths mixed.

THE WALLETS, described: how many traded (the creators left out, and counted), buys per wallet, the ones that look
like bundlers (a buy in the create's own slot: the launch's bundle, never copyable), the buys by age, how many of the
copyable buys their wallet sold within the window; and the first part's leaderboard with what copying it made: the
gap between a wallet's own P&L and its copy's is the reason copy-trading usually fails (the first-block sniper's gains
are gone within our latency).

OUTPUT: --out a JSON with everything; --md the Markdown summary appended ($GITHUB_STEP_SUMMARY); the same summary on
stdout (the job's log is read later).

HONEST LIMITS: paper fills on the chain's recorded trades (no sandwich, no failed or late transaction, nobody reacting
to our order, our impact only through the curve maths); the latency is a model (a real copier sees the buy after it
lands and needs a slot or more of its own: 1.5 s is quick for a public-RPC bot, hence the +2 s check); blockTime is
whole seconds; the coins are a uniform sample of what the live bot watched (its cheap checks at the create applied),
only their first --window-s; a wallet is an address (one person can run many, a bot can be shared); the selection's
best looks better than it is on the first part, and only the held-out part counts, Bonferroni across every
combination. The copier copies only buys among a coin's first N transactions (wallets.py's cap, N its --max-tx): a
rule a live copier can apply as it goes (it counts the coin's transactions), outcome-blind, the same for every coin
and both parts; it says nothing of the buys after them. Past the cap the curve is the bot's tape, its 0.5-1 s
change-only poll: coarser than the chain's trade-by-trade curve (several trades in one reading, a change seen up to a
poll later, an exit can fire later than on the chain), placed by a slot-time fit; and WS past the cap is blind. Even a
pass is a hint for a small live paper test, never a change to config.json. Not financial advice. Standard library
only.
"""

import argparse
import bisect
import collections
import datetime
import hashlib
import importlib.util
import json
import math
import os
import random
import re
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# the trades' reader and the tapes' universe (wallets.py), and through it the study (its cost model, simulate, its
# exits, stats and Bonferroni), the engine (bot) and its rules (newpairs): one copy of each in memory
wallets = _load("memebot_copystudy_wallets", os.path.join(HERE, "wallets.py"))
study = wallets.study
bot, newpairs = study.bot, study.newpairs

INF = float("inf")
EPS = study.EPS
SLOT_S = 0.4                    # a slot is about 400 ms: a whole-second blockTime's slots are spread this far apart
IN_SLOT_S = 0.001               # the trades of one slot this far apart, in their order
Z_RANK = 1.645                  # the wallets' ranking bound (one-sided 95 %), study.py's ranking score's
STRESS_LAT_S = study.STRESS_LAT_S
MAX_WALLET_SHARE = 0.8          # one wallet at most this share of a passing combination's held-out trades
MATCH_TRIES = 5                 # other coins tried for a matched null trade
BLIND_X = 0.7                   # a blind exit's pessimistic value (study.Sim's blind_x): a cut coin's window end
BLIND_MAX = study.BLIND_MAX     # a passing combination's blind share at most (study.py's gate)
MIN_COINS = 10                  # a pass needs held-out copies on at least this many coins (one coin is one draw)
MIN_HOURS = 6                   # ... created in at least this many hours (the hour-cluster SE needs them)
RANDOM_P = 0.05                 # random wallet sets of the same size must do worse in all but this share of draws
EXITS = ("WS", "H30", "H60", "H180", "H300", "X1", "WS-10")
EXIT_TEXT = {
    "WS": "sell when the wallet sells (its first sell after the buy, + our latency)",
    "H30": "hold 30 s", "H60": "hold 60 s", "H180": "hold 180 s", "H300": "hold 300 s",
    "X1": "the bot's scalp X1 (+10 % / -7 % on the cost basis, study's definition)",
    "WS-10": "sell when the wallet sells, or at -10 % on the curve from our fill",
}
RANKINGS = ("copy", "lb")
RANK_TEXT = {"copy": "copy P&L under the exit, shrunk (mean - 1.645 SE, pooled variance)",
             "lb": "the wallet's own P&L in SOL (the leaderboard)"}
AGE_BINS = ((-INF, 0.0, "before t0"), (0.0, 1.0, "0-1 s"), (1.0, 2.0, "1-2 s"), (2.0, 5.0, "2-5 s"),
            (5.0, 30.0, "5-30 s"), (30.0, 120.0, "30-120 s"), (120.0, INF, "120 s+"))
DAYS_FOR_VERDICT = study.DAYS_FOR_VERDICT
# the tape continuation of a coin cut short (THE CURVE)
TAPE_MARGIN_S = 120.0           # a cut coin's tape readings kept from this long before its covered_to to this long
                                # after its planned window (the tape's clock against the chain's: seconds apart at most)
FIT_MIN_N = 5                   # a coin's seconds a slot fitted on at least this many tape readings ...
FIT_MIN_SLOTS = 50              # ... over at least this many slots (20 s), else SLOT_S
FIT_SLOT_S = (0.3, 0.6)         # a fit outside this is not a slot time (a clock jump, a stuck slot): SLOT_S
MINT_RE = re.compile(rb'"m"\s*:\s*"([^"\\]{1,100})"')     # a tape line's mint, found before the line is parsed
CAP_RE = re.compile(r"cap: (\d+) transactions")

LIMITS = [
    "Paper on paper: our copy fills on the chain's own recorded trades with the engine's curve maths, fees, impact, "
    "latency haircut and network + priority fee. Our order was never on the chain: nobody reacted to it, no sandwich, "
    "no failed or late transaction, and the trades after it are as they were.",
    "The latency is a model: we see the copied buy at its own time and fill --latency-s later (a real copier sees it "
    "after it lands and needs a slot or more of its own; 1.5 s is quick for a public-RPC bot): hence the +2 s check. "
    "blockTime is whole seconds; a second's slots are spread 0.4 s apart.",
    "The coins are a uniform random sample (memebot/wallets.py) of what the live bot watched (its cheap checks at the "
    "create applied), and only their first window (600 s): a copy still open then is sold on the last state.",
    "A wallet is an address: one trader can run many, a bot can be shared; a wallet's past is no promise (a good one "
    "can change, stop, or be copied by others ahead of us).",
    "Selection: the best wallets of the first part look better than they are; only the held-out part counts, with a "
    "Bonferroni bound over every combination tried and every earlier look (--looks; the artifacts are kept 30 days: an "
    "older look is forgotten). Even a pass is a hint for a small live paper test, never a change to config.json. Not "
    "financial advice.",
    "Sampling coins, not wallets: a wallet is judged only on the sampled coins it bought, so only busy wallets reach "
    "--min-buys of them (the report's universe: how many of the wallets that bought could be judged). A wallet with a "
    "few big buys a day is almost never judged: a no-pass says nothing about it; only a fetch by wallet could.",
    "The copier copies only buys among a coin's first N transactions (memebot/wallets.py's cap, N the fetch's and "
    "this study's --max-tx; a coin read only under another cap is left out and counted, the report's Data line names "
    "N, its tape line the caps seen): a rule a live copier can apply as it goes (it counts the coin's transactions), "
    "outcome-blind, the same for every coin and both parts; nothing is said of the buys after them.",
    "Past the cap (covered_to) a coin's curve is the bot's own tape of it (--tapes), joined by slot: the bot's 0.5-1 s "
    "change-only poll, coarser than the chain's trade-by-trade curve (several trades in one reading, a change seen up "
    "to a poll later: an exit can fire later than on the chain), placed on the chain's clock by a fit of the coin's "
    "slot time; every fill and sale there is priced on the worse of the two readings around it (the last at or "
    "before the order, the next within a poll: a buy the dearer, a sale the cheaper), since neither alone is safe "
    "(the one before is up to a poll stale, cheap under buying pressure and dear in a dump; the next up to a poll "
    "late, dear in a rise and cheap in a dump); a curve that moves both ways between two readings is not bounded by "
    "them, and a completion's haircut (cx85) is not weighed in the choice; past the tape's own coverage (its end, a "
    "gap, a heartbeat's hole) the end is blind as before. The coins created before the downloaded tapes start are "
    "left out of both parts (their tape is gone, and they are the oldest: all of the first part), counted.",
    "WS past the cap is blind: the tape has no wallets, so a wallet's sell after covered_to is never seen; a WS or "
    "WS-10 copy whose wallet had not sold by then ends blind at covered_to (x0.7, under the blind-share gate), and "
    "the lb ranking values what a wallet still held at covered_to on the chain's state.",
]

CTrade = collections.namedtuple("CTrade",
                                "cv t0 dec fill exit pnl gross blind complete pess why wallet buy age hold wend tape")
# tape: "fill" (our fill, and so its exit, on the tape part of a continued coin), "exit" (filled on the chain, sold on
# the tape part), "" (the chain alone)
Ev = collections.namedtuple("Ev", "t wallet buy sol tokens j slot path order own")   # own: the curve after it is known
Buy = collections.namedtuple("Buy", "id coin wallet t age j sell_t bundle copyable why")


def num(x):
    return wallets.num(x)


def rnd(x, nd=3):
    return study.rnd(x, nd) if isinstance(x, float) else x


def median(xs):
    return study.median(xs)


def pctl(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(q * (len(xs) - 1) + 0.5))]


# ---------------------------------------------------------------- the coins, from their chain trades

class ChainMarket(object):
    """What study.simulate asks the market for on a chain curve: SOL's dollar price (the tape's when it has one, else
    the coin's own from its summary, else study's default) and the tape's holes (none: the chain does not poll)."""

    holes = ()

    def __init__(self, mk, sol_usd):
        self.mk = mk if mk is not None and mk.sol_v else None
        self.sol = sol_usd if sol_usd and sol_usd > 0 else None

    def sol_at(self, t):
        if self.mk is not None:
            return self.mk.sol_at(t)
        return self.sol or study.DEFAULT_SOL_USD

    def hole_from(self, t):
        return INF


class Chain(object):
    """One coin's curve from its chain trades, shaped like study.CoinView for study.simulate: index 0 the state before
    the first trade (the launch state when the first trade is in the create's slot), then the curve after each trade
    with reserves; ts, vs, vt, rs, px, cx (complete), d (this trade's real SOL change); no gaps, no migration line;
    end_t the window's end (covered_to when the fetch stopped short). events: every trade (the creator's too) in
    chain order, with its state index j.
    A coin cut short and continued on its tape (extend_chain): the tape's states follow the chain's in the same
    arrays from index tape_j on (tape_slots their slots), end_t the tape's coverage end (at most the planned window's),
    chain_end the chain's own (covered_to); nj the chain's states (the chain's last state is index nj - 1). On every
    other coin chain_end == end_t, nj == len(ts), tape_j None."""

    __slots__ = ("idx", "mint", "sym", "t0", "hour", "creator", "part", "ts", "vs", "vt", "rs", "px", "cx", "d", "gaps",
                 "migrate_t", "end_t", "events", "create_slot", "mk", "complete", "why", "chain", "on_tape", "first_t",
                 "lo", "sol_src", "window", "cut", "create_t", "chain_end", "nj", "tape_j", "tape_slots", "ext",
                 "tape_why", "_chain_view")

    def __init__(self):
        for k in self.__slots__:
            setattr(self, k, None)

    def unknown_from(self, mk, t):
        """(the first instant at or after t the data does not know the curve, why): the window's end."""
        return (self.end_t if t < self.end_t else t), "window end"

    def cut_short(self):
        """The coin's curve ends before its planned window (the fetch stopped short, or a trade with no reserves cut
        it, self.cut; on a coin continued on its tape, the tape's coverage ended first): its "window end" is the
        data's, not a time a copier could choose (blind, _ctrade)."""
        return self.end_t < self.t0 + self.window - 1e-6

    def extended(self):
        """The tape continued this coin's curve past the chain's coverage (extend_chain)."""
        return self.tape_j is not None and self.end_t > self.chain_end + EPS

    def chain_only(self):
        """This coin as the chain alone knows it: the same arrays (the tape's states past chain_end are never reached:
        every lookup stops at end_t, and the first tape state is after covered_to), its end the chain's own covered_to
        (blind there). For an exit the tape cannot follow (WS: the wallet's sell past covered_to is not seen). A coin
        not continued is its own."""
        if not self.extended():
            return self
        if self._chain_view is None:
            v = Chain()
            for k in self.__slots__:
                setattr(v, k, getattr(self, k))
            v.end_t, v._chain_view = self.chain_end, None
            self._chain_view = v
        return self._chain_view

    def at(self, t):
        return max(0, bisect.bisect_right(self.ts, t + EPS) - 1)

    def complete_by(self, t):
        return self.cx[self.at(t)]


def best_summary(ss, max_tx=None):
    """A coin fetched more than once: the complete summary, else the one that got furthest (covered_to). A probe's
    summary (wallets.py --probe: a decoder check) never counts, nor (max_tx given: the study's N, --max-tx) one read
    under another cap (wallets.fits_cap, the same test as wallets.py's is_done: a coin read at 5000 holds buys past the
    N-th; preferring it because it got further would copy past the N-th on some coins and not on others; and never
    only the other cap's busy coins: a quiet coin of that run is left out too, by its run, never by its activity);
    None when there is no other."""
    ss = [s for s in ss if not s.get("probe") and wallets.fits_cap(s, max_tx)]
    if not ss:
        return None
    def key(s):
        return (s.get("complete") is True, (num(s.get("covered_to")) or -INF) - (num(s.get("lo")) or 0.0),
                str(s.get("fetched") or ""))
    return max(ss, key=key)


def _lam(x):
    v = num(x)
    return None if v is None else int(round(v * 1e9))


def _order(lines):
    """The trades of a coin in chain order: by slot, then within a slot the order their reserves chain (the real SOL
    before a trade + its SOL = after it, in lamports, within 2), else the signature list's (pos, ix). -> (lines in
    order, [chained pairs, pairs checked])."""
    lines = sorted(lines, key=lambda x: (x.get("slot") if isinstance(x.get("slot"), int) and
                                         not isinstance(x.get("slot"), bool) else 0, num(x.get("pos")) or 0,
                                         num(x.get("ix")) or 0))
    out, cur = [], None
    pairs = [0, 0]
    i = 0
    while i < len(lines):
        j = i
        slot = lines[i].get("slot")
        while j < len(lines) and lines[j].get("slot") == slot:
            j += 1
        left = lines[i:j]
        while left:
            pick = 0
            if cur is not None:
                for k, x in enumerate(left):
                    r, s = _lam(x.get("rsol")), _lam(x.get("sol"))
                    if r is not None and s is not None and abs(r - (s if x.get("buy") else -s) - cur) <= 2:
                        pick = k
                        break
            x = left.pop(pick)
            r, s = _lam(x.get("rsol")), _lam(x.get("sol"))
            if r is not None:
                if cur is not None and s is not None:
                    pairs[1] += 1
                    pairs[0] += 1 if abs(r - (s if x.get("buy") else -s) - cur) <= 2 else 0
                cur = r
            out.append(x)
        i = j
    return out, pairs


def _times(lines):
    """A monotone time for each trade in chain order: its blockTime, a second's slots 0.4 s apart (from the second's
    first slot), the trades of one slot 1 ms apart, never past the next whole second."""
    out = []
    first_slot = {}
    for x in lines:
        bt = num(x.get("t"))
        if bt is not None and isinstance(x.get("slot"), int):
            first_slot[bt] = min(first_slot.get(bt, x["slot"]), x["slot"])
    prev, prev_slot, k = -INF, None, 0
    for x in lines:
        bt = num(x.get("t"))
        if bt is None:
            out.append(prev if prev > -INF else None)
            continue
        slot = x.get("slot") if isinstance(x.get("slot"), int) else None
        k = k + 1 if slot is not None and slot == prev_slot else 0
        prev_slot = slot
        off = min(SLOT_S * (slot - first_slot[bt]), 0.9) if slot is not None and bt in first_slot else 0.0
        t = bt + off + min(k * IN_SLOT_S, 0.099)
        t = max(t, prev)
        out.append(t)
        prev = t
    return out


def build_chain(mint, s, lines, tape, mk, cfg, idx):
    """A Chain from a coin's best summary, its trade lines and its tape coin (or None) -> (Chain, None) or (None, why
    it cannot be used)."""
    t0 = num((tape or {}).get("t0")) or num(s.get("t0"))
    if t0 is None:
        return None, "no create time"
    lo, hi = num(s.get("lo")), num(s.get("hi"))
    window = num(s.get("window_s")) or 600.0
    lo = lo if lo is not None else t0 - 120.0
    hi = hi if hi is not None else t0 + window
    complete = s.get("complete") is True               # only the fetch's own true: garbage is not complete
    cov = hi if complete else num(s.get("covered_to"))
    if cov is None or cov <= t0:
        why = str(s.get("why") or "?")
        if why.startswith("pages"):                     # busy long after its window: outcome-dependent (verdict)
            return None, "busy after the window (%s)" % why
        return None, "nothing covered after the create (%s)" % why
    seen, keep = set(), []
    src = s.get("_src")
    for x in lines:
        if src is not None and x.get("_src") != src:
            continue                                    # another run's copy of this coin: only the chosen run's lines
        key = (str(x.get("sig")), str(x.get("ix")))
        bt = num(x.get("t"))
        if key in seen or bt is None or not isinstance(x.get("wallet"), str):
            continue
        if (complete and bt > hi + 1e-9) or (not complete and bt >= cov - 1e-9) or bt < lo - 1e-9:
            continue
        seen.add(key)
        keep.append(x)
    ordered, pairs = _order(keep)
    ts_e = _times(ordered)
    cv = Chain()
    cv.idx, cv.mint, cv.t0, cv.hour = idx, mint, t0, study.hour_of(t0)
    cv.sym = str((tape or {}).get("symbol") or s.get("symbol") or mint[:6])[:16]
    cv.creator = (tape or {}).get("creator") or s.get("creator")
    cv.on_tape = tape is not None
    cv.complete, cv.why, cv.chain, cv.lo = complete, s.get("why"), pairs, lo
    cv.end_t = min(t0 + window, cov) if not complete else hi
    cv.window, cv.cut = window, None
    cs = s.get("create_slot")
    cv.create_slot = cs if isinstance(cs, int) and not isinstance(cs, bool) else None
    if cv.create_slot is None and ordered and ordered[0].get("wallet") == cv.creator:
        cv.create_slot = ordered[0].get("slot")
    sol_s = num(s.get("sol_usd")) or num((tape or {}).get("sol_usd"))
    cv.mk = ChainMarket(mk, sol_s)
    cv.sol_src = "tape" if cv.mk.mk is not None else ("summary" if cv.mk.sol else "default")
    first_t = ts_e[0] if ts_e and ts_e[0] is not None else t0
    cv.first_t = num(ordered[0].get("t")) if ordered else None
    ct = num(s.get("create_t"))                         # the chain's own create time (wallets.py: the history start)
    if ct is None and cv.create_slot is not None:
        ct = next((t for x, t in zip(ordered, ts_e) if x.get("slot") == cv.create_slot and t is not None), None)
    cv.create_t = ct
    ts, vs, vt, rs, px, cx, d = [], [], [], [], [], [], []
    first = next((x for x in ordered if num(x.get("vsol")) and num(x.get("vtok"))), None)
    if first is not None and cv.create_slot is not None and first.get("slot") == cv.create_slot:
        s0 = (newpairs.START_VSOL, newpairs.START_VTOK, 0.0)        # the launch state: no trade yet
    elif first is not None:
        s0 = (float(first["vsol"]), float(first["vtok"]), num(first.get("rsol")) or 0.0)
    else:
        s0 = (newpairs.START_VSOL, newpairs.START_VTOK, 0.0)
    ts.append(min(t0, first_t) - 1e-3)
    vs.append(s0[0]), vt.append(s0[1]), rs.append(s0[2]), px.append(s0[0] / s0[1]), cx.append(False), d.append(0.0)
    events = []
    for k, (x, t) in enumerate(zip(ordered, ts_e)):
        if t is None:
            continue
        v, w, r = num(x.get("vsol")), num(x.get("vtok")), num(x.get("rsol"))
        own = bool(v and w and v > 0 and w > 0) and x.get("path") != "fallback"
        if own:
            r = r if r is not None else v - newpairs.START_VSOL
            ts.append(t), vs.append(v), vt.append(w), rs.append(r), px.append(v / w)
            cx.append(bool(x.get("x")) or cx[-1]), d.append(r - rs[-2])
        elif cv.cut is None and t < cv.end_t:
            # a trade with no reserves of its own (wallets.py's balances fallback, or none decoded): the curve after
            # it is not known until the next trade with them, and a fill on the last known state would be AHEAD of
            # its impact (a copied buy filled at the copied wallet's own price). The coin's curve ends here: no fill
            # or exit after it (buys after it are "our fill past the window", open copies end blind)
            cv.cut, cv.end_t = "a trade with no reserves (%s)" % (x.get("path") or "?"), t
        events.append(Ev(t, x["wallet"], bool(x.get("buy")), num(x.get("sol")) or 0.0, num(x.get("tokens")) or 0.0,
                         len(ts) - 1, x.get("slot"), x.get("path"), k, own))
    cv.ts, cv.vs, cv.vt, cv.rs, cv.px, cv.cx, cv.d = ts, vs, vt, rs, px, cx, d
    cv.gaps, cv.migrate_t, cv.events = [], None, events
    cv.chain_end, cv.nj = cv.end_t, len(ts)
    if cv.end_t <= t0:
        return None, "nothing covered after the create (%s)" % cv.cut
    return cv, None


# ---------------------------------------------------------------- a cut coin continued on the bot's tape

def continuable(cv):
    """A coin whose curve the tape may continue: cut short at the chain's covered_to (the cap, a budget, a hole), not
    by a trade with no reserves (cv.cut: the chain's own later trades and the tape would both describe the curve after
    it), and not complete."""
    return not cv.complete and cv.cut is None and cv.cut_short()


def _tape_reading(obj):
    """A tape "c" line -> (t, slot, vsol, vtok, rsol, complete, odd) in SOL and whole tokens (recorder.reading: the
    units told apart by size), odd the line's "o" or None; None when it cannot be read."""
    try:
        r = study.recorder.reading(obj)
    except (TypeError, ValueError, KeyError, OverflowError):
        return None
    return (r["t"], r["slot"], r["vsol"], r["vtok"], r["rsol"], bool(r["complete"]), r.get("odd"))


def tape_lines(folder, want):
    """ONE streamed pass over the tapes (every file under folder, its subfolders too: the workflow's artifacts) for
    the coins to continue: want {mint: (lo, hi)}, the tape-clock stretch whose readings are kept. A line is read at a
    time (never a file in memory: the tapes are about 140 MB) and parsed only when its mint, found in its raw bytes
    first, is in want: the other coins' lines cost a regex. -> ({mint: {"c": [reading tuples in [lo, hi]], "pre": the
    latest reading before lo (the tape's coverage at the join may begin long before it), "end": [(t, why)], "gap":
    [t]}}, counts). Memory: the kept coins' readings in their stretch, a tuple each (_tape_reading)."""
    out, n = {}, collections.Counter()
    if not folder or not want:
        return out, dict(n)
    for _, path in study.recorder.tape_files(folder, deep=True):
        try:
            fh = open(path, "rb")
        except OSError:
            continue
        n["files"] += 1
        with fh:
            for ln in fh:
                m = MINT_RE.search(ln)
                if m is None:
                    continue
                mint = m.group(1).decode("utf-8", "replace")
                w = want.get(mint)
                if w is None:
                    continue
                try:
                    obj = json.loads(ln.decode("utf-8", "replace"))
                except ValueError:
                    n["unreadable"] += 1
                    continue
                if not isinstance(obj, dict) or obj.get("m") != mint:
                    continue
                k, t = obj.get("k"), num(obj.get("t"))
                if t is None or k not in ("c", "end", "gap"):
                    continue
                d = out.setdefault(mint, {"c": [], "pre": None, "end": [], "gap": []})
                n[k] += 1
                if k == "c":
                    r = _tape_reading(obj)
                    if r is None:
                        n["unreadable"] += 1
                    elif t < w[0]:
                        p = d["pre"]
                        if p is None or (r[0], r[1] or -1) > (p[0], p[1] or -1):
                            d["pre"] = r
                    elif t <= w[1]:
                        d["c"].append(r)
                        n["kept"] += 1
                elif k == "end":
                    d["end"].append((t, str(obj.get("why") or "")))
                else:
                    d["gap"].append(t)
    n["coins"] = len(out)
    return out, dict(n)


def slot_seconds(rows):
    """The seconds a slot on a coin's tape: a least-squares fit of its readings' t (the poll's answer, to the
    microsecond) against their slots. rows: (t, slot, ...) in slot order -> (seconds, how): "fit" (FIT_MIN_N readings
    or more over FIT_MIN_SLOTS slots or more, the fit inside FIT_SLOT_S), else SLOT_S: "default" (too few), "off" (a
    fit outside the range: a clock jump, a stuck slot)."""
    n = len(rows)
    if n < FIT_MIN_N or rows[-1][1] - rows[0][1] < FIT_MIN_SLOTS:
        return SLOT_S, "default"
    s0, t0 = rows[0][1], rows[0][0]
    xs = [r[1] - s0 for r in rows]
    ys = [r[0] - t0 for r in rows]
    mx, my = math.fsum(xs) / n, math.fsum(ys) / n
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return SLOT_S, "default"
    b = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    if not FIT_SLOT_S[0] <= b <= FIT_SLOT_S[1]:
        return SLOT_S, "off"
    return b, "fit"


def _same_state(vsol, vtok, rsol, cv, j):
    return abs(rsol - cv.rs[j]) < newpairs.MOVE and abs(vtok - cv.vt[j]) <= 1e-9 * max(1.0, cv.vt[j]) and \
        abs(vsol - cv.vs[j]) < newpairs.MOVE


def extend_chain(cv, tp, mk):
    """Continue a coin cut short at covered_to (continuable) on its tape lines tp (tape_lines' for its mint, or None)
    with the tape's market mk (study.Market of the system lines: the heartbeats' holes; or None), THE CURVE's rules:
    the readings past the chain's last trade's slot, placed on the chain's clock at their slot (the chain's last
    (slot, time) + seconds a slot, slot_seconds), never before covered_to or the chain's last trade; the odd ones
    skipped, the same state again left out, a completion the curve's end; the tape's coverage from its last reading
    inside the chain's coverage to the first end, gap or hole after it (else its last reading), never past the planned
    window. -> (None, stats) when continued (cv's arrays grown in place, end_t moved, tape_j / tape_slots / ext set),
    else (why not, stats) with cv as it was."""
    st = {"after": None, "joined": 0, "odd": 0, "unchanged": 0, "older": 0, "no_slot": 0, "unusable": 0}
    if cv.cx[cv.nj - 1]:
        return "completed on the chain", st
    last = cv.events[-1] if cv.events else None
    if last is None or not isinstance(last.slot, int) or isinstance(last.slot, bool):
        return "no chain trade to join at", st
    st["after"] = 0                                     # the readings past the chain's last slot (below)
    if tp is None:
        return "not on the tapes", st
    s_last, t_last, cov = last.slot, last.t, cv.chain_end
    rows = []
    for r in ([tp["pre"]] if tp.get("pre") else []) + list(tp.get("c") or ()):
        if r[1] is None:
            st["no_slot"] += 1                          # joined by slot: a reading without one cannot be
        else:
            rows.append(r)
    rows.sort(key=lambda r: (r[0], r[1]))
    seq, top = [], None
    for r in rows:                                      # the bot's own order: an older slot than the last is left out
        if top is not None and r[1] < top:
            st["older"] += 1
            continue
        seq.append(r)
        top = r[1]
    st["after"] = sum(1 for r in seq if r[1] > s_last)
    if not seq:
        return "no tape readings", st
    b, how = slot_seconds(seq)
    lead = median([r[0] - t_last - b * (r[1] - s_last) for r in seq])  # the tape's clock less the chain's
    st.update(slot_s=b, fit=how, lead_s=lead)

    def at_slot(s):
        return t_last + b * (s - s_last)

    k = -1                                              # the tape's last reading inside the chain's coverage
    for i, r in enumerate(seq):
        if r[1] <= s_last or at_slot(r[1]) <= cov + EPS:
            k = i
        else:
            break
    if k < 0:
        return "not watched at the cut", st
    start = seq[k][0]
    # the tape's coverage from there, on its own clock: the first end line, gap line or heartbeat hole, else its last
    # reading (change-only: nothing is vouched for after it)
    u, why = seq[-1][0], "the last reading"
    ends = sorted(e for e in tp.get("end") or () if e[0] >= start - EPS)
    if ends:
        u, why = ends[0][0], "end " + (ends[0][1] or "?")
    g = min((x for x in tp.get("gap") or () if x >= start - EPS), default=None)
    if g is not None and g < u:
        u, why = g, "gap"
    h = mk.hole_from(start) if mk is not None and getattr(mk, "holes", None) else INF
    if h < u:
        u, why = h, "tape hole"
    end_w = cv.t0 + cv.window
    floor = max(cov, t_last) + IN_SLOT_S
    j0 = len(cv.ts)
    slots, done = [], False
    ts, vs, vt, rs, px, cx, d = cv.ts, cv.vs, cv.vt, cv.rs, cv.px, cv.cx, cv.d

    def put(t, v, w, r, x, s):
        ts.append(t), vs.append(v), vt.append(w), rs.append(r), px.append(v / w), cx.append(x)
        d.append(r - rs[-2])
        slots.append(s)

    for r in seq:
        t_r, s, vsol, vtok, rsol, x, odd = r
        if s <= s_last:
            continue                                    # the chain's own trades describe it
        if t_r > u + EPS:
            break                                       # past the tape's coverage
        t = max(at_slot(s), floor, ts[-1] + IN_SLOT_S)
        if t > end_w + EPS:
            break                                       # past the planned window: never needed
        rd = {"vsol": vsol, "vtok": vtok, "rsol": rsol, "complete": x, "odd": odd}
        bad = newpairs.curve_sane(rd)
        rr = newpairs.read_curve({"vsol": vsol, "vtok": vtok, "rsol": rsol, "complete": x, "slot": s}) \
            if vsol else None
        if x and (bad is None or newpairs.complete_flag(rd, bad)):
            # the curve completed: into this state when it is one (the last buy), else the state before (a
            # migration withdrew the reserves: newpairs.apply_reading's way); nothing after it
            if bad is None and rr is not None and rr["rsol"] >= rs[-1] - newpairs.MOVE:
                put(t, rr["vsol"], rr["vtok"], rr["rsol"], True, s)
            else:
                put(t, vs[-1], vt[-1], rs[-1], True, s)
            st["joined"] += 1
            done = True
            break
        if bad is not None:
            st["odd"] += 1                              # never priced, filled or exited on (the bot's own rule)
            continue
        if rr is None:
            st["unusable"] += 1
            continue
        if _same_state(rr["vsol"], rr["vtok"], rr["rsol"], cv, len(ts) - 1):
            st["unchanged"] += 1
            continue
        put(t, rr["vsol"], rr["vtok"], rr["rsol"], False, s)
        st["joined"] += 1
    e = u - lead                                        # the tape's coverage end on the chain's clock
    if not done and why == "end complete" and e < end_w:
        # the recorder's "end" complete: the curve migrated (study.py's "end complete": sold into the last state)
        t = max(e, floor, ts[-1] + IN_SLOT_S)
        if t <= end_w + EPS:
            put(t, vs[-1], vt[-1], rs[-1], True, None)
            done = True
    e = min(max(e, ts[-1]), end_w)
    why_not = None
    if e <= cov + EPS:
        why_not = "the tape's coverage ends at the cut (%s)" % why
    elif len(ts) == j0:
        # nothing moved on the tape after the cut: the curve stayed, if the tape saw the chain's last state. Its last
        # usable reading the loop could compare (inside the tape's coverage and the planned window), not only the
        # ones inside the chain's coverage: under the cap covered_to is the next second, so the first reading that
        # shows the chain's last trade often lands just past it ("unchanged" above); every usable one past the cut
        # equals the chain's last state here, and with none the in-coverage one decides as before
        ref = next((q for q in reversed(seq) if q[0] <= u + EPS and (q[1] <= s_last or at_slot(q[1]) <= end_w + EPS)
                    and q[6] is None and q[2] and newpairs.curve_sane(
                        {"vsol": q[2], "vtok": q[3], "rsol": q[4], "complete": q[5]}) is None), None)
        rq = newpairs.read_curve({"vsol": ref[2], "vtok": ref[3], "rsol": ref[4], "complete": ref[5]}) \
            if ref is not None else None
        if rq is None or not _same_state(rq["vsol"], rq["vtok"], rq["rsol"], cv, cv.nj - 1):
            why_not = "the tape's last reading before the cut disagrees with the chain"
    if why_not is not None:
        for a in (ts, vs, vt, rs, px, cx, d):
            del a[j0:]
        return why_not, st
    cv.end_t, cv.tape_j, cv.tape_slots = e, j0, slots
    st.update(end_why=why, added_s=e - cov, to_window_end=e >= end_w - 1e-6, completed=done, flat=len(ts) == j0)
    cv.ext = st
    return None, st


def continue_on_tapes(chains, tapes_dir, mk, say=None):
    """Every coin cut short at covered_to (continuable) continued on its tape (extend_chain), one pass over the tapes
    for their mints only (tape_lines) -> the counts for the report: the cut coins, how many continued and by how many
    seconds, how many to their planned window's end, how many had no tape reading after their cut, why the others
    were not, the readings joined and skipped, the seconds a slot fitted. Without tapes_dir only the cut coins are
    counted (each ends blind at covered_to, as before)."""
    cut = [cv for cv in chains if continuable(cv)]
    for cv in cut:
        cv.tape_why = "no --tapes"
    out = {"tapes": bool(tapes_dir), "cut": len(cut), "extended": 0, "to_window_end": 0, "added_s_median": None,
           "added_s_p90": None, "no_readings_after_cut": 0, "flat": 0, "completed": 0, "joined": 0, "odd": 0,
           "unchanged": 0, "older": 0, "no_slot": 0, "not_continued": {}, "end_why": {}, "fit": {},
           "slot_s_median": None, "no_reserves_cut": sum(1 for cv in chains if cv.cut is not None),
           "lines": {}}
    if not tapes_dir or not cut:
        if cut:
            out["not_continued"] = {"no --tapes": len(cut)}
        return out
    want = {cv.mint: (cv.chain_end - TAPE_MARGIN_S, cv.t0 + cv.window + TAPE_MARGIN_S) for cv in cut}
    lines, n = tape_lines(tapes_dir, want)
    out["lines"] = n
    why_not, ends, fits = collections.Counter(), collections.Counter(), collections.Counter()
    added, slot_s = [], []
    for cv in cut:
        why, st = extend_chain(cv, lines.get(cv.mint), mk)
        cv.tape_why = why.split(" (")[0] if why is not None else ""      # "": continued (the per-part counts)
        lines.pop(cv.mint, None)                        # done with its lines
        out["no_readings_after_cut"] += 1 if st.get("after") == 0 else 0     # None: never looked (no join point)
        for key in ("joined", "odd", "unchanged", "older", "no_slot"):
            out[key] += st.get(key) or 0
        if st.get("fit"):
            fits[st["fit"]] += 1
        if why is not None:
            why_not[why.split(" (")[0]] += 1
            continue
        out["extended"] += 1
        out["to_window_end"] += 1 if st["to_window_end"] else 0
        out["flat"] += 1 if st["flat"] else 0
        out["completed"] += 1 if st["completed"] else 0
        ends["window end" if st["to_window_end"] else st["end_why"]] += 1
        added.append(st["added_s"])
        slot_s.append(st["slot_s"])
    out.update(not_continued=dict(why_not), end_why=dict(ends), fit=dict(fits),
               added_s_median=rnd(median(added), 1), added_s_p90=rnd(pctl(added, 0.9), 1),
               slot_s_median=rnd(median(slot_s), 4))
    if say:
        say("copystudy · tape continuation: %d coins cut short, %d continued (median +%s s, %d to their window's "
            "end), %d with no tape reading after their cut, %d readings joined (%d odd skipped)" % (
                out["cut"], out["extended"], out["added_s_median"], out["to_window_end"],
                out["no_readings_after_cut"], out["joined"], out["odd"]))
    return out


def tapes_start(tapes_dir, system=()):
    """Where the downloaded tapes start (epoch seconds), or None without a tape file: the earliest tape's UTC hour
    (recorder.tape_files: the files are named by it), or later, the earliest job's own "start" line in it (a job
    that started at 14:20 writes its 14:00 file from 14:20; the job before it is not downloaded)."""
    files = study.recorder.tape_files(tapes_dir, deep=True) if tapes_dir else []
    if not files:
        return None
    t = float(files[0][0])
    starts = [num(x.get("t")) for x in system or () if isinstance(x, dict) and x.get("k") == "start"]
    starts = [x for x in starts if x is not None]
    return max(t, min(starts)) if starts else t


def load(trades_dir, tapes_dir=None, cfg=None, say=None, max_tx=wallets.DEFAULTS["max_tx"]):
    """The coins with their chain trades -> (chains, counts, the tape market or None). A coin fetched twice is one.
    max_tx: the study's N (the copier's "first N transactions", --max-tx; None: any): a coin read only under another
    cap is left out ("fetched under another cap", best_summary; the next fetch at N reads it again: wallets.is_done).
    With tapes_dir, a coin created before the downloaded tapes start (tapes_start) is left out of BOTH parts
    ("created before the downloaded tapes"): the trades are kept 30 days and pile up across a chain of runs, the tapes
    are a sliding window (and kept 14 days), so the coins that lost their tape are always the oldest, all in the
    first part of the create-time split, and their cut coins could not be continued while the held-out ones are; one
    rule by create time alone, the same for every coin (never only the cut ones: being cut depends on the coin's
    activity), outcome-blind, counted."""
    cfg = cfg if cfg is not None else bot.load_config(bot.CONFIG)
    summaries, trades = wallets.read_trades(trades_dir)
    n_lines = sum(len(v) for v in trades.values())
    tcoins, system, tcounts = wallets.tape_coins(tapes_dir, cfg) if tapes_dir else ({}, [], {})
    mk = study.Market(system, cfg).finish() if system else None
    t_from = tapes_start(tapes_dir, system)
    chains, n = [], collections.Counter()
    unusable = collections.Counter()
    paths, kinds, tags = collections.Counter(), collections.Counter(), collections.Counter()
    other_t0 = []                                       # the create times of the coins read under another cap only
    for mint in sorted(summaries):
        s = best_summary(summaries[mint], max_tx)
        n["coins"] += 1
        if s is None:
            probe = all(isinstance(x, dict) and x.get("probe") for x in summaries[mint])
            unusable["a probe only" if probe else "fetched under another cap"] += 1
            if not probe:                               # by part of the split later (run: other_cap_by_part)
                o = best_summary(summaries[mint])
                t0 = num((tcoins.get(mint) or {}).get("t0"))
                other_t0.append(t0 if t0 is not None else num((o or {}).get("t0")))
            trades.pop(mint, None)
            continue
        for into, field in ((paths, "paths"), (kinds, "tx_kinds"), (tags, "cpi_tags")):
            got = s.get(field)
            for p, c in (got.items() if isinstance(got, dict) else ()):
                into[str(p)] += c if isinstance(c, int) and not isinstance(c, bool) else 0
        cv, why = build_chain(mint, s, trades.pop(mint, None) or [], tcoins.get(mint), mk, cfg, len(chains))
        if cv is None:
            unusable[why.split(" (")[0]] += 1
            continue
        if t_from is not None and cv.t0 < t_from - EPS:
            unusable["created before the downloaded tapes"] += 1
            continue
        chains.append(cv)
        n["complete" if cv.complete and cv.cut is None else "partial"] += 1
        n["on_tape"] += 1 if cv.on_tape else 0
    if say:
        say("copystudy · %d coins with trades (%d usable), %d trade lines" % (n["coins"], len(chains), n_lines))
    caps = collections.Counter()
    for cv in chains:
        m = CAP_RE.search(str(cv.why or "")) if not cv.complete else None
        if m:
            caps[int(m.group(1))] += 1
    ext = continue_on_tapes(chains, tapes_dir, mk, say)  # the cut coins on the bot's tape (THE CURVE)
    counts = {"coins": n["coins"], "usable": len(chains), "complete": n["complete"], "partial": n["partial"],
              "caps": {str(k): v for k, v in sorted(caps.items())}, "tape_ext": ext, "max_tx": max_tx,
              "other_cap": unusable.get("fetched under another cap", 0), "other_cap_t0": other_t0,
              "tapes_from": study.iso(t_from) if t_from is not None else None,
              "before_tapes": unusable.get("created before the downloaded tapes", 0),
              "on_tape": n["on_tape"], "unusable": dict(unusable), "paths": dict(paths), "tx_kinds": dict(kinds),
              "cpi_tags": dict(tags), "tape": tcounts,
              "partial_why": dict(collections.Counter(
                  ("a trade with no reserves" if c.cut else str(c.why or "").split(":")[0]) for c in chains
                  if not c.complete or c.cut)),
              "windows": dict(collections.Counter("%g s" % c.window for c in chains))}
    return chains, counts, mk


# ---------------------------------------------------------------- the buys, the copies

def split(chains, frac, embargo_s):
    """study.py's split, the same arithmetic: the create-time range [first, last + 1 ms], split at its `frac`;
    held-out from the split on, the last embargo_s before it left out of both ("embargo"), the rest "first". -> (the
    range's start, its end, the split time)."""
    t0s = [cv.t0 for cv in chains]
    lo, hi = min(t0s), max(t0s) + 1e-3
    at = lo + float(frac) * (hi - lo)
    for cv in chains:
        cv.part = "held" if cv.t0 >= at else ("embargo" if cv.t0 >= at - embargo_s else "first")
    return lo, hi, at


def buys_of(chains, min_delay_s, latency_s):
    """Every buy of every coin -> [Buy] (the creators' left out, counted) and the counts. copyable: at least
    min_delay_s after the create by the tape's clock (t0: when the bot's feed had it) AND by the chain's (the create's
    own blockTime: a feed or runner clock off by seconds never makes a bundle buy look late), not in the create's own
    slot (a bundle: never copyable, whatever the clocks say), not the creator's, the curve after it known (a buy with
    no reserves of its own would be filled on the state before it: look-ahead), our fill inside the window; sell_t:
    the wallet's first sell of the coin after this buy (None: not within the window)."""
    out, n = [], collections.Counter()
    for cv in chains:
        nxt = {}
        for e in reversed(cv.events):                 # each buy's next sell by the same wallet, in chain order
            if not e.buy:
                nxt[e.wallet] = e.t
            else:
                nxt.setdefault(("buy", e.order), nxt.get(e.wallet))
        for e in cv.events:
            if cv.creator and e.wallet == cv.creator:
                n["creator_buys" if e.buy else "creator_sells"] += 1
                continue
            if not e.buy:
                continue
            age = e.t - cv.t0
            bundle = cv.create_slot is not None and e.slot == cv.create_slot
            chain_age = e.t - cv.create_t if cv.create_t is not None else age
            if bundle:
                why = "in the create's own slot"
            elif min(age, chain_age) < min_delay_s - 1e-9:
                why = "before the min delay"
            elif not e.own:
                why = "its curve after it unknown"
            elif e.t + latency_s >= cv.end_t - 1e-9:
                why = "our fill past the window"
            else:
                why = None
            out.append(Buy(len(out), cv.idx, e.wallet, e.t, age, e.j, nxt.get(("buy", e.order)), bundle,
                           why is None, why))
            n["buys"] += 1
            n["copyable" if why is None else why] += 1
    n["creator_coins"] = sum(1 for cv in chains if cv.creator and any(e.wallet == cv.creator for e in cv.events))
    return out, dict(n)


class WalletSell(study.Policy):
    """Out when the copied wallet sells: its first sell after the copied buy, seen at its time, our sale filled the
    latency later; a wallet that sold before our fill (within our latency) is followed out right after the fill.
    stop: also out at that curve gain (% from our fill), WS-10."""

    basis = "curve"

    def __init__(self, t_sell, stop=None):
        self.t_sell, self.stop = t_sell, stop

    def deadline(self, pos):
        return INF if self.t_sell is None else max(self.t_sell, pos.t_fill)

    def on_clock(self, pos, t):
        return 1.0, ("the wallet sold" if self.t_sell > pos.t_fill + EPS else "the wallet sold before our fill")

    def on_reading(self, pos, j):
        if self.stop is not None and pos.gain_curve() <= self.stop + 1e-9:
            return 1.0, "stop %+g%% (curve)" % self.stop
        return None


def fixed_policies(cfg):
    x1 = study.exit_policies(cfg)["X1"][0]
    return {"H30": study.Hold(30), "H60": study.Hold(60), "H180": study.Hold(180), "H300": study.Hold(300), "X1": x1}


def policy(ex, b, fixed):
    if ex == "WS":
        return WalletSell(b.sell_t)
    if ex == "WS-10":
        return WalletSell(b.sell_t, -10.0)
    return fixed[ex]


HOLD_S = {"H30": 30.0, "H60": 60.0, "H180": 180.0, "H300": 300.0}


def fast_clock_exit(cv, dec, deadline, sim):
    """study.simulate, exactly, for an exit that only has a clock and no reading rule (study.Hold without a take,
    WalletSell without a stop), on a Chain (no gaps, no migration line, the window's end its only unknown) with the
    sim's own fill rule (study.fill_index, sim.mode: "at"; or "join", the study's: "at" on the chain's part, from
    chain_end on the worse of the tape's two readings around the order, the fill the dearer, the clock's sale the
    cheaper): the fill, then the first of a completing
    trade (sold into its state at the haircut), the window's end (sold on the last state) or the clock (sold `l_out`
    later on the state then), found by bisection instead of stepping through
    every trade (a busy coin has thousands; every buy times every hold would be quadratic). deadline(t_fill) -> the
    clock's time (INF: none). -> (study.Trade, None), (None, why not), or (None, None) when the slow path must decide
    (a decision before the first trade). tests/test_copystudy.py checks it against study.simulate."""
    ts = cv.ts
    n = len(ts)
    if n > 1 and dec < ts[1] - EPS:
        return None, None
    t_send = dec + sim.l_in
    unk = cv.end_t if dec < cv.end_t else dec
    fi = study.fill_index(cv, t_send, sim.poll_s, sim.mode, "buy")
    if fi < 0:
        return None, "no state"
    t_fill = max(t_send, ts[fi])
    if unk <= t_fill + EPS:
        return None, "not polled at the fill"
    if cv.cx[fi]:
        return None, "curve complete"
    mk, costs = cv.mk, sim.costs
    got = costs.buy(cv.vs[fi], cv.vt[fi], mk.sol_at(t_fill))
    if got is None:
        return None, "no fill"
    tokens, cost, _ = got
    pe = cv.px[fi]
    d = deadline(t_fill)
    jend = bisect.bisect_left(ts, d) if d < INF else n          # the trades before the clock (a tie: the clock first)
    jw = bisect.bisect_right(ts, unk + EPS)                     # the first trade past the window's end
    jc = _first_complete(cv, fi + 1)                            # the first completing trade after the fill
    lim = min(jend, jw)
    blind = complete = False
    if jc < lim:                                                # it completed while held: into its state, the haircut
        k, hc, t_x, sol_t = jc, sim.haircut, ts[jc], mk.sol_at(ts[jc])
        complete, why = True, "completed: sold into the last curve state"
    elif jw < jend or d == INF or unk <= d + EPS:               # the window ended first: the last state
        pj = max(fi, min(jw, jend) - 1)
        k = max(pj, bisect.bisect_left(ts, unk - EPS) - 1)
        hc, t_x, sol_t = 1.0, unk, mk.sol_at(unk)
        blind, why = True, "blind: window end"
    else:                                                       # the clock: sold l_out later
        pj = max(fi, jend - 1)
        t_out = d + sim.l_out
        k = max(study.fill_index(cv, t_out, sim.poll_s, sim.mode, "sell"), pj)
        t_x = max(t_out, ts[k])
        why = "clock"
        if t_x >= unk - EPS:
            k = max(pj, bisect.bisect_left(ts, unk - EPS) - 1)
            t_x, blind = unk, True
            why = "clock (filled blind: window end)"
        hc = 1.0
        if cv.cx[k]:
            complete, hc = True, sim.haircut
        sol_t = mk.sol_at(t_x)
    sold = costs.sell(cv.vs[k], cv.vt[k], tokens, sol_t, haircut=hc)
    pnl = (sold - cost) / cost * 100
    gross = (tokens * cv.px[k] * hc / (tokens * pe) - 1) * 100
    pess = (sold - sold * (1 - sim.blind_x) - cost) / cost * 100 if blind else pnl
    return study.Trade(cv.idx, cv.t0, dec, t_fill, t_x, pnl, gross, blind, complete, pess, why), None


def _first_complete(cv, j):
    """The first index at or after j whose state is complete (cx is monotone: once complete, always), else len."""
    cx = cv.cx
    if not cx[-1] or j >= len(cx):
        return len(cx)
    lo, hi = j, len(cx) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cx[mid]:
            hi = mid
        else:
            lo = mid + 1
    return lo


def copy_trade(cv, b, ex, sim, fixed):
    """One copy of buy b under exit ex -> (CTrade, None) or (None, why not). The clock-only exits (the holds, WS) by
    fast_clock_exit, the others (X1, WS-10: a rule on every trade) by study.simulate itself. On a coin continued on
    its tape, every exit runs on the joined path but WS / WS-10 whose wallet had not sold by covered_to: the tape
    has no wallets, so its sell after that is never seen, and the copy is judged on the chain alone (cv.chain_only():
    blind at covered_to, as without the tape; a fill past covered_to then is "not polled at the fill")."""
    if ex in ("WS", "WS-10") and b.sell_t is None:
        cv = cv.chain_only()
    tr = why = None
    if ex in HOLD_S or ex == "WS":
        h = HOLD_S.get(ex)
        if h is not None:
            def deadline(t_fill):
                return t_fill + h
        else:
            def deadline(t_fill):
                return INF if b.sell_t is None else max(b.sell_t, t_fill)
        tr, why = fast_clock_exit(cv, b.t, deadline, sim)
        if tr is not None:
            if h is not None:
                why0 = "held %g s" % h
            elif b.sell_t is not None and b.sell_t > tr.fill + EPS:
                why0 = "the wallet sold"
            else:
                why0 = "the wallet sold before our fill"
            if tr.why.startswith("clock"):
                tr = tr._replace(why=tr.why.replace("clock", why0, 1))
    if tr is None and why is None:
        tr, why = study.simulate(cv, cv.mk, b.t, policy(ex, b, fixed), sim)
    if tr is None:
        return None, why
    return _ctrade(tr, b.wallet, b.id, b.t - cv.t0, cv.cut_short(), cv.chain_end if cv.extended() else None), None


def _ctrade(tr, wallet, bid, age, cut=False, chain_end=None):
    """A study.Trade as a copy. Its "window end" (the only unknown on a chain curve) is exact on a coin whose window
    ran its planned length: the curve's last state IS the curve then, and the planned end is a time a copier could
    choose. On a coin cut short (cut: the fetch stopped at covered_to, or a trade with no reserves ended it, or the
    tape that continued it ended first) that end is the data's, never a copier's choice, and the cuts hit the busy
    coins (the pumps) more often: that exit is BLIND, as study.py's are (pess at BLIND_X, and the blind_share gate).
    chain_end: a continued coin's covered_to (judged on its joined path): tape "fill" when our fill is at or past it,
    "exit" when only the sale is."""
    wend = bool(tr.blind)
    blind = wend and bool(cut)
    pess = ((1 + tr.pnl / 100.0) * BLIND_X - 1) * 100 if blind else tr.pnl
    tape = ""
    if chain_end is not None:
        tape = "fill" if tr.fill >= chain_end - EPS else ("exit" if tr.exit >= chain_end - EPS else "")
    return CTrade(tr.cv, tr.t0, tr.dec, tr.fill, tr.exit, tr.pnl, tr.gross, blind, tr.complete, pess,
                  ("window end (cut short: blind)" if blind else "window end") if wend else tr.why, wallet, bid, age,
                  max(0.0, tr.exit - tr.fill), wend, tape)


class Book(object):
    """Every copy simulated once per (exit, fill model), on demand: {(exit, sim key): {buy id: CTrade or None}}."""

    def __init__(self, chains, buys, sims, fixed):
        self.chains, self.buys, self.sims, self.fixed = chains, buys, sims, fixed
        self.memo = collections.defaultdict(dict)
        self.why = collections.Counter()

    def get(self, b, ex, sk="base"):
        m = self.memo[(ex, sk)]
        if b.id not in m:
            tr, why = copy_trade(self.chains[b.coin], b, ex, self.sims[sk], self.fixed)
            m[b.id] = tr
            if tr is None and sk == "base":
                self.why[why] += 1
        return m[b.id]

    def trades(self, bs, ex, sk="base"):
        out = []
        for b in bs:
            t = self.get(b, ex, sk)
            if t is not None:
                out.append(t)
        return out


# ---------------------------------------------------------------- the wallets: eligible, ranked

def eligible_copy(first_buys, min_buys):
    """Wallets with at least min_buys copyable first-part buys on at least min_buys distinct coins -> sorted list."""
    n, coins = collections.Counter(), collections.defaultdict(set)
    for b in first_buys:
        if b.copyable:
            n[b.wallet] += 1
            coins[b.wallet].add(b.coin)
    return sorted(w for w in n if n[w] >= min_buys and len(coins[w]) >= min_buys)


def shrunk_bound(pn, var_pool, k):
    """mean - 1.645 x SE with the variance shrunk toward the pool's (k pseudo-trades): the copy ranking's score."""
    n = len(pn)
    if not n:
        return None
    mean = math.fsum(pn) / n
    var = statistics.variance(pn) if n > 1 else 0.0
    v = ((n - 1) * var + k * var_pool) / (n - 1 + k) if (n - 1 + k) > 0 else var_pool
    return mean - Z_RANK * math.sqrt(max(0.0, v) / n)


def rank_copy(first_buys, pool, book, ex, k):
    """The eligible wallets ranked by their shrunk copy bound under exit ex (first part only) -> [(wallet, score, n,
    mean)], the best first (ties by address). The units are COINS: each wallet's first copyable buy of each coin
    (the one a copier holding one position a coin would copy, copier_book), n its coins; 25 buys into one lucky pump
    are one outcome, never 25 (the review's p8: such a wallet ranked first on one coin)."""
    pool = set(pool)
    by = collections.defaultdict(list)
    seen = set()
    for b in sorted(first_buys, key=lambda x: (x.t, x.id)):
        if b.copyable and b.wallet in pool and (b.wallet, b.coin) not in seen:
            t = book.get(b, ex)
            if t is not None:
                seen.add((b.wallet, b.coin))
                by[b.wallet].append(t.pnl)
    every = [p for w in by for p in by[w]]
    var_pool = statistics.variance(every) if len(every) > 1 else 0.0
    rows = []
    for w in pool:
        pn = by.get(w) or []
        sc = shrunk_bound(pn, var_pool, k)
        rows.append((w, sc if sc is not None else -INF, len(pn), math.fsum(pn) / len(pn) if pn else None))
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows


def raw_pnl(chains, fee_pct, part="first"):
    """Every wallet's own P&L on the coins of `part` (the creators left out): per (wallet, coin) the SOL its sells
    brought less pump.fun's fee, less what its buys cost with the fee, plus what it still held at the window's end
    sold on the last state (bot.curve_sell_sol). -> {wallet: {"sol", "in", "buys", "coins", "trades": {coin: [sol,
    in, first buy age]}}}. The last state is the CHAIN's (index nj - 1): on a coin cut short it is the state at
    covered_to, even when the tape continued the curve, since the wallet's sells after covered_to are not seen (the
    tape has no wallets): what it held then is valued then, never on a later tape state it may not have held into."""
    f = fee_pct / 100.0
    out = {}
    for cv in chains:
        if cv.part != part:
            continue
        per = {}
        for e in cv.events:
            if cv.creator and e.wallet == cv.creator:
                continue
            p = per.setdefault(e.wallet, [0.0, 0.0, 0.0, 0.0, 0, None])    # out, in, tokens bought, sold, buys, age
            if e.buy:
                p[1] += e.sol * (1 + f)
                p[2] += e.tokens
                p[4] += 1
                if p[5] is None:
                    p[5] = e.t - cv.t0
            else:
                p[0] += e.sol * (1 - f)
                p[3] += e.tokens
        jl = cv.nj - 1 if cv.nj else len(cv.ts) - 1        # the chain's own last state (covered_to when cut)
        for w, p in per.items():
            left = max(0.0, p[2] - p[3])
            mtm = bot.curve_sell_sol(cv.vs[jl], cv.vt[jl], left, fee_pct) if left > 0 and not cv.cx[jl] else \
                (left * cv.px[jl] * (1 - f) if left > 0 else 0.0)
            sol = p[0] + mtm - p[1]
            r = out.setdefault(w, {"sol": 0.0, "in": 0.0, "buys": 0, "coins": 0, "trades": {}})
            r["sol"] += sol
            r["in"] += p[1]
            r["buys"] += p[4]
            r["coins"] += 1 if p[4] else 0
            if p[4]:
                r["trades"][cv.idx] = [sol, p[1], p[5]]
    return out


def rank_lb(raw, min_buys):
    """The leaderboard: wallets with min_buys buys on as many first-part coins, by their own SOL P&L, the best first."""
    rows = [(w, r["sol"], r["buys"], r["coins"]) for w, r in raw.items() if r["buys"] >= min_buys and
            r["coins"] >= min_buys]
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows


# ---------------------------------------------------------------- the held-out judgement

def copier_book(trades, max_open):
    """The copies a copier could hold, from a combination's copies (CTrades) in the order of their decisions: ONE
    position a coin (the first selected wallet's copyable buy that filled; later buys of a coin already copied are
    left out), at most max_open open at once (config.json's: first come, first served; a copy is open from its
    decision to its exit). Each copy is priced on the chain alone, as before: with one a coin, never stacked on our
    own earlier order. -> (the book's copies, {"same coin": n, "book full": n}). The review's p10: 22-50 % of the
    copies were opened while one of the same coin was open, up to 12 a coin, against the bot's one a coin and 8."""
    out, skipped = [], collections.Counter()
    taken, open_ = set(), []
    for t in sorted(trades, key=lambda x: (x.dec, x.buy)):
        if t.cv in taken:
            skipped["same coin"] += 1
            continue
        open_ = [x for x in open_ if x > t.dec + EPS]
        if len(open_) >= max_open:
            skipped["book full"] += 1
            continue
        taken.add(t.cv)
        open_.append(t.exit)
        out.append(t)
    return out, dict(skipped)


def judged(trades, order_usd, boot, seed, z):
    """study.stats on a book's copies, with the clusters a pass must stand on: the distinct coins and hours, and the
    Bonferroni lower bound only with at least 2 hours (study.stats' hour-cluster SE is 0 with one hour, and a bound on
    the trade-level SE alone let 16 copies of one coin pass at +40 %: the review's p1). The minimum detectable mean:
    z x SE, the mean a combination needed for its lower bound to clear 0 (and the copies it would need at the SD seen
    for a +5 % edge)."""
    st = study.stats(trades, order_usd, boot=boot if len(trades) > 1 else 0, seed=seed, z=z, by_hour=True)
    st["coins"] = len(set(t.cv for t in trades))
    if st.get("lower") is not None and (st.get("hours") or 0) < 2:
        st["lower"] = None
    se = st.get("se")
    st["mde"] = z * se if se is not None and (st.get("hours") or 0) >= 2 else None
    sd = st.get("sd")
    st["n_for_5pct"] = int(math.ceil((z * sd / 5.0) ** 2)) if sd else None
    return st


def wallet_shares(trades):
    """(wallets that traded, the busiest one's share, its address, the mean without its trades)."""
    if not trades:
        return 0, None, None, None
    c = collections.Counter(t.wallet for t in trades)
    w, k = c.most_common(1)[0]
    rest = [t.pnl for t in trades if t.wallet != w]
    return len(c), k / len(trades), w, (math.fsum(rest) / len(rest) if rest else None)


def per_wallet(trades, top=10):
    """The busiest wallets of a combination's trades: [{"wallet", "n", "share", "mean"}], the most trades first."""
    by = collections.defaultdict(list)
    for t in trades:
        by[t.wallet].append(t.pnl)
    rows = sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]
    return [{"wallet": w, "n": len(p), "share": rnd(len(p) / len(trades)), "mean": rnd(math.fsum(p) / len(p))}
            for w, p in rows]


def random_sets(pool, k, held_by_w, ours, draws, seed, key):
    """Random wallet sets of k from the pool (the same eligibility), their pooled held-out mean: -> {"draws", "mean",
    "p"} (p: the share of draws at or above ours, with the +1 correction), or None when the pool is no bigger than k
    (every draw would be the selected set itself)."""
    pool = sorted(pool)
    if len(pool) <= k or draws <= 0 or ours is None:
        return {"draws": 0, "mean": None, "p": None, "note": "the pool is the selected set itself" if len(pool) <= k
                else None}
    rng = random.Random("%s:%s" % (seed, key))
    means = []
    for _ in range(draws):
        s = rng.sample(pool, k)
        tot = n = 0
        for w in s:
            g = held_by_w.get(w)
            if g:
                tot += g[0]
                n += g[1]
        if n:
            means.append(tot / n)
    if not means:
        return {"draws": 0, "mean": None, "p": None, "note": "no random set traded on the held-out part"}
    ge = sum(1 for m in means if m >= ours - 1e-12)
    return {"draws": len(means), "mean": math.fsum(means) / len(means), "p": (1 + ge) / (1 + len(means)),
            "p90": pctl(means, 0.9)}


def matched_null(trades, ex, held_chains, sim, fixed, seed, key):
    """study's BASE-A at the same age, paired: each copied trade against a random other held-out coin bought at the same
    age (decision age), the same exit (WS / WS-10: held as long as the copy was, WS-10 with its stop). -> {"n",
    "mean", "mean_diff", "se"}. A null coin is bought only at an age before its chain_end (covered_to: among its
    first N transactions), the copier's own rule, the same for every coin: every copy's buy is before its own coin's
    covered_to (buys_of reads the chain's buys only), so a null entry past the null coin's cap would be a buy the copier
    can never make (late buys into the busiest, already capped coins), and copy minus null would compare two different
    populations. On a coin continued on its tape (end_t past chain_end) the tape part serves the null's fill and exits
    only, as it does a copy's."""
    rng = random.Random("%s:%s:null" % (seed, key))
    diffs, base = [], []
    for t in trades:
        age = t.dec - t.t0
        if ex == "WS":
            pol = study.Hold(max(0.0, t.hold))
        elif ex == "WS-10":
            pol = study.Scalp(basis="curve", sl=-10.0, t_max=max(1e-3, t.hold))
        else:
            pol = fixed[ex]
        got = None
        for _ in range(MATCH_TRIES):
            cv = held_chains[rng.randrange(len(held_chains))]
            if (cv.idx == t.cv or cv.t0 + age + sim.l_in >= cv.end_t - 1e-9
                    or cv.t0 + age >= cv.chain_end - 1e-9):  # past its cap: never a buy the copier could make
                continue
            tr, _ = study.simulate(cv, cv.mk, cv.t0 + age, pol, sim)
            if tr is not None:
                got = tr
                break
        if got is None:
            continue
        base.append(got.pnl)
        diffs.append(t.pnl - got.pnl)
    if not diffs:
        return {"n": 0, "mean": None, "mean_diff": None, "se": None}
    return {"n": len(diffs), "mean": math.fsum(base) / len(base), "mean_diff": math.fsum(diffs) / len(diffs),
            "se": statistics.stdev(diffs) / math.sqrt(len(diffs)) if len(diffs) > 1 else None}


# the gates (the module's doc): COST ones (the copies beat the costs, on enough coins and hours, robustly) and SKILL
# ones (the WALLETS did it: random sets of the same size, every wallet, a random coin at the same age all did worse);
# a combination that clears every cost gate and fails a skill one is "the market, not the wallets", never a pass
COST_GATES = ("held_out_n", "held_out_coins", "held_out_hours", "held_out_mean", "bonferroni_lower", "first_part_mean",
              "blind_share", "latency_plus_2s", "complete_x085", "not_one_wallet")
SKILL_GATES = ("random_sets", "vs_every_wallet", "same_age_coin")


def gates(st, first, lat2, cx85, n_w, share, min_trades, rs=None, vs_all=None, nul=None, z=None):
    """The PASS gates of a combination (the module's doc), on its copier's book (copier_book): each {"ok", "value",
    "need"}. rs: random_sets()'s; vs_all: its per-copy mean less every wallet's (the same exit); nul: matched_null()'s
    paired difference against a random coin at the same age, its lower bound mean_diff - z x SE."""
    n = st.get("n") or 0
    rs, nul = rs or {}, nul or {}
    p = rs.get("p")
    md, se = nul.get("mean_diff"), nul.get("se")
    nl = md - z * se if md is not None and se is not None and z is not None else None
    return {
        "held_out_n": {"ok": n >= min_trades, "value": n, "need": ">= %d" % min_trades},
        "held_out_coins": {"ok": (st.get("coins") or 0) >= MIN_COINS, "value": st.get("coins") or 0,
                           "need": ">= %d" % MIN_COINS},
        "held_out_hours": {"ok": (st.get("hours") or 0) >= MIN_HOURS, "value": st.get("hours") or 0,
                           "need": ">= %d" % MIN_HOURS},
        "held_out_mean": {"ok": n > 0 and st["mean"] > 0, "value": rnd(st.get("mean")), "need": "> 0"},
        "bonferroni_lower": {"ok": n > 1 and (st.get("lower") or -INF) > 0, "value": rnd(st.get("lower")),
                             "need": "> 0 (2 hours or more)"},
        "first_part_mean": {"ok": (first.get("mean") or -INF) > 0, "value": rnd(first.get("mean")), "need": "> 0"},
        "blind_share": {"ok": n > 0 and (st.get("blind_share") or 0.0) <= BLIND_MAX + 1e-12,
                        "value": rnd(st.get("blind_share")), "need": "<= %g" % BLIND_MAX},
        "latency_plus_2s": {"ok": lat2 is not None and lat2 >= 0, "value": rnd(lat2), "need": ">= 0"},
        "complete_x085": {"ok": cx85 is not None and cx85 >= 0, "value": rnd(cx85), "need": ">= 0"},
        "not_one_wallet": {"ok": n_w >= 2 and share is not None and share <= MAX_WALLET_SHARE + 1e-12,
                           "value": [n_w, rnd(share)], "need": ">= 2 wallets, the busiest <= %g" % MAX_WALLET_SHARE},
        "random_sets": {"ok": p is not None and p <= RANDOM_P + 1e-12, "value": rnd(p),
                        "need": "<= %g (random wallet sets of the same size did as well in at most this share)" % RANDOM_P},
        "vs_every_wallet": {"ok": vs_all is not None and vs_all > 0, "value": rnd(vs_all),
                            "need": "> 0 (its copies' mean over every wallet's)"},
        "same_age_coin": {"ok": nl is not None and nl > 0, "value": rnd(nl),
                          "need": "> 0 (vs a random coin at the same age: the Bonferroni lower bound of the paired "
                                  "difference)"},
    }


def _mean(ts):
    return math.fsum(t.pnl for t in ts) / len(ts) if ts else None


def tape_copies(held_all, first_all):
    """The copies the tape continuation touched, by exit, in the totals (every copy of every copyable buy: held-out
    and first part): n, filled on the tape part (fill and exit there), filled on the chain and sold on the tape part,
    and the blind ones."""
    out = {}
    for ex in EXITS:
        row = {}
        for part, ts in (("held", held_all.get(ex) or []), ("first", first_all.get(ex) or [])):
            row[part] = {"n": len(ts), "filled_on_tape": sum(1 for t in ts if t.tape == "fill"),
                         "exited_on_tape": sum(1 for t in ts if t.tape == "exit"),
                         "blind": sum(1 for t in ts if t.blind)}
        out[ex] = row
    return out


# ---------------------------------------------------------------- the study

def base_sim(costs, latency_s, cfg):
    """The study's fill model (every copy, baseline and ranking; lat2 / cx85 are it .but()): our latency each way, no
    haircut, nothing blind-scaled here (_ctrade does), and the fill rule "join" (study.fill_index): "at" on the chain's
    part (every trade is recorded: the state then is exact), from a continued coin's chain_end on the worse of the
    tape's last reading at or before the order and its next one within a poll (the poll is study.py's --poll-s, the
    slower of the bot's two: curve_poll_sec while it holds, curve_idle_sec else, 1 s), a buy the dearer, a sale the
    cheaper: the reading before is up to a poll stale (cheap under the buying pressure a copied buy comes in, dear in
    a dump), the next one up to a poll late (dear in a rise, cheap in a dump: a take sold into a rise, a fill in a
    dump); the worse of the two is the safe side for both while the curve moves one way between them."""
    poll = max(num(cfg.get("curve_poll_sec")) or 0.0, num(cfg.get("curve_idle_sec")) or 0.0) or 1.0
    return study.Sim(costs, latency_s, latency_s, poll, "join", 1.0, 1.0, INF)


def read_looks(folder):
    """The earlier looks at held-out data: every copystudy*.json under folder (the workflow pulls the earlier runs'
    copystudy-<run id>-<attempt> artifacts there, one an attempt) -> {look id: its "look"} (a broken or foreign file
    is skipped; two attempts that judged the same coins the same way are one look: keyed by its id)."""
    out = {}
    if not folder or not os.path.isdir(folder):
        return out
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for name in sorted(names):
            if not (name.startswith("copystudy") and name.endswith(".json")):
                continue
            try:
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError):
                continue
            lk = doc.get("look") if isinstance(doc, dict) else None
            if isinstance(lk, dict) and isinstance(lk.get("id"), str) and isinstance(lk.get("combos"), int) \
                    and not isinstance(lk.get("combos"), bool) and 0 < lk["combos"] <= 10 ** 4:
                out[lk["id"]] = lk
    return out


def look_id(held_mints, settings):
    """One look's identity: the held-out coins judged and the settings that judge them, the cap N (max_tx) among them:
    the same coins read under another cap are other data (the same data judged the same way again is the same look,
    not a new one). A run that continued coins on their tapes (settings "tape_sig": the continued coins and their new
    ends) judges them another way: another look. Every id changed when N joined the keys: a report from before (no
    "max_tx") that judged the same coins the same way counts as one more look, never as this one (the Bonferroni
    count errs high, the conservative side)."""
    keys = ("split", "embargo_s", "latency_s", "min_delay_s", "min_buys", "order_usd", "min_trades", "ks", "exits",
            "rankings", "max_open", "max_tx")
    got = {k: settings.get(k) for k in keys}
    if settings.get("tape_sig"):
        got["tape_sig"] = settings["tape_sig"]
    body = json.dumps({"held": sorted(held_mints), "settings": got}, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def tape_by_part(chains):
    """The cut coins' tape continuation by part of the split ({part: {"cut", "continued", "not_continued": {why: n}}}):
    the two parts must be treated alike (a part whose cut coins lost their tapes is judged on other curves)."""
    out = {}
    for cv in chains:
        if cv.tape_why is None:
            continue
        d = out.setdefault(cv.part or "?", {"cut": 0, "continued": 0, "not_continued": {}})
        d["cut"] += 1
        if cv.tape_why == "":
            d["continued"] += 1
        else:
            d["not_continued"][cv.tape_why] = d["not_continued"].get(cv.tape_why, 0) + 1
    return out


def other_cap_by_part(t0s, at, embargo_s):
    """The coins left out as "fetched under another cap" by the part of the split their create time falls in (split's
    own rule: held-out from the split time on, the embargo the embargo_s before it, else the first part; "?" without
    a create time): {part: n}. The review's study/R2: a cap's drop must never strip one part of its busy coins while
    the other keeps them; wallets.fits_cap drops another cap's coins by their run (quiet and busy alike), and this
    says where in the split they fall (they are the oldest: an earlier run's)."""
    out = {"first": 0, "embargo": 0, "held": 0}
    for t in t0s or ():
        k = "?" if t is None else ("held" if t >= at else ("embargo" if t >= at - embargo_s else "first"))
        out[k] = out.get(k, 0) + 1
    return out


def tape_sig(chains):
    """The tape continuation's part in a look's identity (look_id): a short hash of every continued coin and the end
    the tape gave it (to 0.1 s), or None when none was continued."""
    got = sorted("%s:%.1f" % (cv.mint, cv.end_t) for cv in chains if cv.extended())
    return hashlib.sha256("|".join(got).encode("utf-8")).hexdigest()[:12] if got else None


def run(trades_dir, tapes_dir=None, split_frac=0.7, embargo_s=900.0, latency_s=1.5, min_delay_s=2.0, min_buys=5,
        balance=85.0, order_usd=None, min_trades=15, ks=(5, 20, 100), seed=7, boot=2000, random_draws=200, cfg=None,
        out=None, loaded=None, looks_dir=None, max_tx=wallets.DEFAULTS["max_tx"]):
    """The whole copy study -> the report dict (the module's doc). loaded: (chains, counts, mk) already read.
    looks_dir: the earlier runs' reports (read_looks): every earlier look at held-out data is another test, so the
    Bonferroni bound covers this run's combinations AND every earlier look's (a changed setting is a new look).
    max_tx: the copier's N (load: only the coins read under it; part of the look's identity)."""
    say = out or (lambda *a: None)
    wall = time.monotonic()
    cfg = cfg if cfg is not None else bot.load_config(bot.CONFIG)
    chains, counts, mk = loaded if loaded is not None else load(trades_dir, tapes_dir, cfg, say, max_tx)
    order_usd = float(order_usd) if order_usd else float(cfg.get("position_pct", 10.0)) / 100.0 * float(balance)
    costs = study.Costs(cfg, order_usd)
    max_open = max(1, int(num(cfg.get("max_open")) or 8))       # the copier's book holds what the bot's would
    rep = {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "trades_dir": trades_dir, "tapes_dir": tapes_dir, "limits": LIMITS,
           "data": {k: v for k, v in counts.items() if k != "other_cap_t0"}}
    ks = tuple(sorted(set(int(k) for k in ks if int(k) > 0)))
    settings = {"split": split_frac, "embargo_s": embargo_s, "latency_s": latency_s, "min_delay_s": min_delay_s,
                "min_buys": min_buys, "order_usd": round(order_usd, 2), "balance": balance, "min_trades": min_trades,
                "ks": list(ks), "seed": seed, "boot": boot, "random_sets": random_draws, "exits": list(EXITS),
                "rankings": list(RANKINGS), "max_wallet_share": MAX_WALLET_SHARE, "rank_z": Z_RANK,
                "max_open": max_open, "min_coins": MIN_COINS, "min_hours": MIN_HOURS, "random_p": RANDOM_P,
                "blind_max": BLIND_MAX, "max_tx": max_tx}
    rep["settings"] = settings
    if not chains:
        rep["verdict"] = {"pass": [], "text": "no copy rule beats costs on held-out data",
                          "why": ["no coin with its chain trades in %s: nothing to judge (run memebot/wallets.py fetch "
                                  "first)" % trades_dir]}
        rep["markdown"] = markdown(rep)
        return rep
    lo, hi, at = split(chains, split_frac, embargo_s)
    if counts.get("other_cap"):
        rep["data"]["other_cap_by_part"] = other_cap_by_part(counts.get("other_cap_t0"), at, embargo_s)
    sol_med = median([cv.mk.sol_at(cv.t0) for cv in chains])
    settings.update(since=study.iso(lo), until=study.iso(hi), split_at=study.iso(at),
                    first_part_h=round((at - lo) / 3600.0, 2), held_out_h=round((hi - at) / 3600.0, 2),
                    sol_usd_median=rnd(sol_med, 2),
                    sol_from=dict(collections.Counter(cv.sol_src for cv in chains)))
    rep["costs"] = {"model": "bot.curve_buy_tokens / curve_sell_sol, curve_fee_pct %g, latency_slip_pct %g each way, "
                             "%g SOL a order" % (costs.fee_pct, costs.slip, costs.fee_sol),
                    "round_trip": [costs.round_trip(v, sol_med) for v in (32.0, 40.0, 60.0)]}
    sims = {"base": base_sim(costs, latency_s, cfg)}
    settings["fill"], settings["poll_s"] = sims["base"].mode, sims["base"].poll_s
    sims["lat2"] = sims["base"].but(l_in=latency_s + STRESS_LAT_S, l_out=latency_s + STRESS_LAT_S)
    sims["cx85"] = sims["base"].but(haircut=0.85)
    fixed = fixed_policies(cfg)
    buys, bcount = buys_of(chains, min_delay_s, latency_s)
    first_buys = [b for b in buys if chains[b.coin].part == "first"]
    held_buys = [b for b in buys if chains[b.coin].part == "held" and b.copyable]
    book = Book(chains, buys, sims, fixed)
    parts = collections.Counter(cv.part for cv in chains)
    rep["coins"] = coin_facts(chains, parts)
    rep["wallets"] = describe_wallets(chains, buys, bcount, min_buys)
    say("copystudy · %d coins (first %d, held-out %d, embargo %d), %d buys, %d copyable (%.1f s)" % (
        len(chains), parts["first"], parts["held"], parts["embargo"], len(buys), bcount.get("copyable", 0),
        time.monotonic() - wall))

    # the first part: who is eligible, the two rankings
    pool_copy = eligible_copy(first_buys, min_buys)
    raw = raw_pnl(chains, costs.fee_pct, "first")
    lb_rows = rank_lb(raw, min_buys)
    pool_lb = [r[0] for r in lb_rows]
    ranks = {}
    for ex in EXITS:
        ranks[("copy", ex)] = rank_copy(first_buys, pool_copy, book, ex, min_buys)
    say("copystudy · first part: %d wallets eligible to copy, %d on the leaderboard (%.1f s)" % (
        len(pool_copy), len(pool_lb), time.monotonic() - wall))

    # the held-out part, per wallet and exit (the baselines' material)
    held_by = {ex: collections.defaultdict(lambda: [0.0, 0]) for ex in EXITS}
    held_all = {}
    for ex in EXITS:
        ts = book.trades(held_buys, ex)
        held_all[ex] = ts
        for t in ts:
            g = held_by[ex][t.wallet]
            g[0] += t.pnl
            g[1] += 1
    held_chains = [cv for cv in chains if cv.part == "held"]
    say("copystudy · held-out copies simulated (%.1f s)" % (time.monotonic() - wall))
    rep["tape"] = dict(counts.get("tape_ext") or {}, copies=tape_copies(
        held_all, {ex: book.trades([b for b in first_buys if b.copyable], ex) for ex in EXITS}),
        by_part=tape_by_part(chains))

    combos = []
    for rk in RANKINGS:
        for ex in EXITS:
            order = [r[0] for r in (ranks[("copy", ex)] if rk == "copy" else lb_rows)]
            for k in ks:
                combos.append({"key": "%s · top %d · %s" % (rk, k, ex), "ranking": rk, "k": k, "exit": ex,
                               "wallets": order[:k], "pool": len(order)})
    M = len(combos)
    held_mints = [cv.mint for cv in chains if cv.part == "held"]
    settings["tape_sig"] = tape_sig(chains)
    lid = look_id(held_mints, settings)
    earlier = {k: v for k, v in read_looks(looks_dir).items() if k != lid}
    m_all = M + sum(v["combos"] for v in earlier.values())
    z = study.zq(1 - 0.025 / max(1, m_all))
    rep["look"] = {"id": lid, "generated": rep["generated"], "combos": M, "held_coins": len(held_mints)}
    rep["looks"] = {"earlier": len(earlier), "earlier_combos": m_all - M, "bonferroni_m": m_all,
                    "ids": sorted(earlier)[:50]}
    rep["tried"] = {"combos": M, "z": round(z, 3), "bonferroni": "two-sided (1 - 0.05/%d) interval: z = %.3f, lower = "
                    "mean - z x max(SE trade, SE hour)%s" % (m_all, z, (
                        " (%d combinations here and %d of %d earlier looks at held-out data)" % (
                            M, m_all - M, len(earlier))) if earlier else ""),
                    "not_copied": dict(book.why)}
    rows = []
    for c in combos:
        sel = set(c["wallets"])
        ex = c["exit"]
        every = [t for t in held_all[ex] if t.wallet in sel]           # every copy of every selected buy
        held, skipped = copier_book(every, max_open)                    # the book a copier could hold: judged
        first, _ = copier_book(book.trades([b for b in first_buys if b.copyable and b.wallet in sel], ex), max_open)
        fst = study.stats(first, order_usd)
        st = judged(held, order_usd, boot, seed, z)
        st_every = study.stats(every, order_usd)
        hb = [buys[t.buy] for t in held]
        lat2 = _mean(book.trades(hb, ex, "lat2"))
        cx85 = _mean(book.trades(hb, ex, "cx85"))
        n_w, share, top_w, without = wallet_shares(held)
        pool = pool_copy if c["ranking"] == "copy" else pool_lb
        # selection skill: per copy, against random sets of the same size and every wallet (the same units)
        rs = random_sets(pool, len(c["wallets"]), held_by[ex], st_every.get("mean"), random_draws, seed, c["key"])
        vs_all = st_every["mean"] - _mean(held_all[ex]) if every and held_all[ex] else None
        nul = matched_null(held, ex, held_chains, sims["base"], fixed, seed, c["key"]) if held else \
            {"n": 0, "mean": None, "mean_diff": None, "se": None}
        g = gates(st, fst, lat2, cx85, n_w, share, min_trades, rs, vs_all, nul, z)
        row = {"key": c["key"], "ranking": c["ranking"], "k": c["k"], "exit": ex, "exit_text": EXIT_TEXT[ex],
               "selected": len(c["wallets"]), "pool": c["pool"], "wallets": c["wallets"],
               "first": study.small(fst), "held": study.small(st), "held_every_copy": study.small(st_every),
               "book_left_out": skipped, "lat2_mean": rnd(lat2), "cx85_mean": rnd(cx85),
               "wallets_traded": n_w, "top_wallet": top_w, "top_wallet_share": rnd(share),
               "mean_without_top_wallet": rnd(without), "wallet_shares": per_wallet(held),
               "window_end_share": rnd(sum(1 for t in held if t.wend) / len(held)) if held else None,
               "tape_fill": sum(1 for t in held if t.tape == "fill"),
               "tape_exit": sum(1 for t in held if t.tape == "exit"),
               "completed_share": rnd(sum(1 for t in held if t.complete) / len(held)) if held else None,
               "vs_all": rnd(vs_all),
               "random_sets": {k: rnd(v) for k, v in rs.items()}, "matched_coin": {k: rnd(v) for k, v in nul.items()},
               "gates": g, "passes": all(v["ok"] for v in g.values()),
               "beats_costs": all(g[k]["ok"] for k in COST_GATES),
               "trades": [{"mint": chains[t.cv].mint, "sym": chains[t.cv].sym, "wallet": t.wallet,
                           "age": rnd(t.age, 1), "hold": rnd(t.hold, 1), "pnl": rnd(t.pnl, 2), "why": t.why,
                           "tape": t.tape}
                          for t in held][:300]}
        rows.append(row)
    rows.sort(key=lambda r: (-(r["held"].get("lower") if r["held"].get("lower") is not None else -INF), r["key"]))
    rep["combos"] = rows
    say("copystudy · %d combinations judged on the held-out part (Bonferroni z %.2f) (%.1f s)" % (
        M, z, time.monotonic() - wall))

    # the baselines and the leaderboard
    rep["baselines"] = baselines(chains, held_all, buys, first_buys, book, fixed, sims["base"], order_usd, seed, boot)
    rep["leaderboard"] = leaderboard(raw, lb_rows, chains, first_buys, book, min_buys)
    rep["first_part_ranking"] = {ex: [{"wallet": w, "score": rnd(sc if sc > -INF else None), "n": n,
                                       "mean": rnd(mn)} for w, sc, n, mn in ranks[("copy", ex)][:20]]
                                 for ex in EXITS}
    rep["selection"] = {"copy_pool": len(pool_copy), "lb_pool": len(pool_lb), "min_buys": min_buys,
                        "copy_rank": RANK_TEXT["copy"], "lb_rank": RANK_TEXT["lb"],
                        "first_part_coins": parts["first"], "first_part_buys": len(first_buys)}
    rep["universe"] = universe(counts, rep["wallets"], len(pool_copy))
    rep["verdict"] = verdict(rows, chains, counts, hi - lo, min_trades)
    if earlier:
        rep["verdict"]["why"].append("%d earlier look%s at held-out data (the reports in %s): the bound covers their %d "
                                     "combinations too" % (len(earlier), "" if len(earlier) == 1 else "s", looks_dir,
                                                           m_all - M))
    rep["look"]["verdict"] = rep["verdict"]["text"][:400]
    rep["wall_s"] = round(time.monotonic() - wall, 1)
    rep["markdown"] = markdown(rep)
    say("copystudy · done (%.1f s)" % rep["wall_s"])
    return rep


def universe(counts, wallets_doc, eligible):
    """What the sample can say about whom: the coins sampled against the tapes' watched coins, and the share of the
    wallets that bought that could be judged at all (eligible: min_buys copyable first-part buys on as many coins).
    Sampling coins favours the busiest wallets: a wallet buying a few coins a day rarely reaches min_buys sampled
    coins, so a no-pass says nothing about it (only a fetch by wallet could: the module's honest limits)."""
    tape = counts.get("tape") or {}
    watched = tape.get("watched")
    buyers = (wallets_doc or {}).get("buyers") or 0
    return {"watched_on_tapes": watched, "coins_fetched": counts.get("coins"),
            "sampled_share": rnd(counts.get("coins") / watched, 3) if watched else None,
            "buyers": buyers, "eligible": eligible, "eligible_share": rnd(eligible / buyers, 4) if buyers else None}


def coin_facts(chains, parts):
    trades = [len(cv.events) for cv in chains]
    offs = [cv.first_t - cv.t0 for cv in chains if cv.first_t is not None and cv.create_slot is not None
            and cv.events and cv.events[0].slot == cv.create_slot]
    ch = [sum(cv.chain[0] for cv in chains), sum(cv.chain[1] for cv in chains)]
    return {"n": len(chains), "first": parts["first"], "held": parts["held"], "embargo": parts["embargo"],
            "complete": sum(1 for cv in chains if cv.complete), "on_tape": sum(1 for cv in chains if cv.on_tape),
            "trades": sum(trades), "trades_median": median(trades), "trades_p90": pctl(trades, 0.9),
            "completed_curves": sum(1 for cv in chains if cv.cx[-1]),
            "chain": ch, "chain_share": rnd(ch[0] / ch[1], 4) if ch[1] else None,
            "create_offset_s_median": rnd(median(offs), 2), "create_offset_n": len(offs),
            "window_s_median": rnd(median([cv.chain_end - cv.t0 for cv in chains]), 1),
            "known_s_median": rnd(median([cv.end_t - cv.t0 for cv in chains]), 1),
            "extended": sum(1 for cv in chains if cv.extended())}


def describe_wallets(chains, buys, bcount, min_buys):
    """How many wallets, how many buys each, the bundlers, the creators, the buys by age, the sells within the
    window."""
    per = collections.Counter(b.wallet for b in buys)
    coins = collections.defaultdict(set)
    for b in buys:
        coins[b.wallet].add(b.coin)
    traders = set(per)
    for cv in chains:
        for e in cv.events:
            if not (cv.creator and e.wallet == cv.creator):
                traders.add(e.wallet)
    bundle_w = collections.Counter(b.wallet for b in buys if b.bundle)
    only_bundle = sum(1 for w in bundle_w if bundle_w[w] == per[w])
    ages = collections.Counter()
    for b in buys:
        for a, z, name in AGE_BINS:
            if a <= b.age < z:
                ages[name] += 1
                break
    cop = [b for b in buys if b.copyable]
    sold = [b for b in cop if b.sell_t is not None]
    holds = [b.sell_t - b.t for b in sold]
    counts = sorted(per.values())
    return {"traders": len(traders), "buyers": len(per), "buys": len(buys),
            "buys_per_wallet": {"median": median(counts), "p90": pctl(counts, 0.9), "max": counts[-1] if counts else 0},
            "repeat_wallets": sum(1 for w in per if per[w] >= min_buys and len(coins[w]) >= min_buys),
            "bundlers": {"wallets": len(bundle_w), "buys": sum(bundle_w.values()),
                         "only_in_the_create_slot": only_bundle,
                         "note": "a buy in the create's own slot: the launch's bundle (never copyable)"},
            "creators": {"buys": bcount.get("creator_buys", 0), "sells": bcount.get("creator_sells", 0),
                         "coins": bcount.get("creator_coins", 0), "note": "the create line's creator: left out of "
                                                                          "every wallet number, still in the curve"},
            "by_age": {name: ages.get(name, 0) for _, _, name in AGE_BINS},
            "copyable": len(cop), "not_copyable": {k: v for k, v in bcount.items()
                                                   if k in ("in the create's own slot", "before the min delay",
                                                            "our fill past the window", "its curve after it unknown")},
            "copyable_sold_in_window": len(sold), "wallet_hold_s": {"median": rnd(median(holds), 1),
                                                                     "p90": rnd(pctl(holds, 0.9), 1)}}


def baselines(chains, held_all, buys, first_buys, book, fixed, sim, order_usd, seed, boot):
    """(1) every wallet's copyable buys, per exit (held-out; the first part's eligible-or-not too); BASE-A: every
    held-out coin at 30 / 60 / 120 s under the fixed exits (descriptive: no gate reads it). A plain fixed-age buy, not
    the copier's "first N transactions" rule: on a coin continued on its tape it may enter on the tape part (known
    curve, a buy a fixed-age bot could make), unlike matched_null, which keeps the copier's rule."""
    out = {"all_wallets": {}, "base_a": []}
    for ex in EXITS:
        st = study.stats(held_all[ex], order_usd, boot=min(boot, 1000) if len(held_all[ex]) > 1 else 0, seed=seed,
                         by_hour=True)
        fs = study.stats(book.trades([b for b in first_buys if b.copyable], ex), order_usd)
        out["all_wallets"][ex] = {"held": study.small(st), "first": study.small(fs), "text": EXIT_TEXT[ex]}
    held = [cv for cv in chains if cv.part == "held"]
    for a in (30.0, 60.0, 120.0):
        for ex in ("H30", "H60", "H180", "H300", "X1"):
            got = []
            for cv in held:
                if cv.t0 + a + sim.l_in >= cv.end_t - 1e-9 or cv.complete_by(cv.t0 + a):
                    continue
                tr, _ = study.simulate(cv, cv.mk, cv.t0 + a, fixed[ex], sim)
                if tr is not None:
                    got.append(_ctrade(tr, None, None, a, cv.cut_short(), cv.chain_end if cv.extended() else None))
            st = study.stats(got, order_usd)
            out["base_a"].append({"key": "BASE-A %gs | %s" % (a, ex), "age": a, "exit": ex,
                                  "held": study.small({k: st.get(k) for k in ("n", "mean", "median", "win", "trim5")})})
    return out


def leaderboard(raw, lb_rows, chains, first_buys, book, min_buys, top=10):
    """The first part's leaderboard (the wallets' own P&L) with what copying each made, and its top single trades
    (wallet x coin) with the copy of their first copyable buy."""
    copy_of = collections.defaultdict(lambda: collections.defaultdict(list))
    first_copy = {}
    for b in first_buys:
        if not b.copyable:
            continue
        for ex in ("WS", "H60"):
            t = book.get(b, ex)
            if t is not None:
                copy_of[b.wallet][ex].append(t.pnl)
        k = (b.wallet, b.coin)
        if k not in first_copy:
            first_copy[k] = b
    rows = []
    for w, sol, nb, nc in lb_rows[:top]:
        r = raw[w]
        cw = copy_of.get(w) or {}
        rows.append({"wallet": w, "sol": rnd(sol, 4), "pct": rnd(100.0 * sol / r["in"], 1) if r["in"] else None,
                     "buys": nb, "coins": nc,
                     "copyable": sum(1 for b in first_buys if b.wallet == w and b.copyable),
                     "median_buy_age": rnd(median([v[2] for v in r["trades"].values() if v[2] is not None]), 1),
                     "copy_ws_mean": rnd(math.fsum(cw["WS"]) / len(cw["WS"])) if cw.get("WS") else None,
                     "copy_h60_mean": rnd(math.fsum(cw["H60"]) / len(cw["H60"])) if cw.get("H60") else None})
    trades = []
    for w, r in raw.items():
        for ci, (sol, cin, age) in r["trades"].items():
            trades.append((sol, w, ci, cin, age))
    trades.sort(key=lambda x: (-x[0], x[1]))
    tops = []
    for sol, w, ci, cin, age in trades[:top]:
        b = first_copy.get((w, ci))
        t = book.get(b, "WS") if b is not None else None
        tops.append({"wallet": w, "sym": chains[ci].sym, "mint": chains[ci].mint, "sol": rnd(sol, 4),
                     "pct": rnd(100.0 * sol / cin, 1) if cin else None, "first_buy_age": rnd(age, 2),
                     "copy_ws": rnd(t.pnl, 2) if t is not None else None,
                     "copy_note": None if t is not None else (
                         "no copyable buy (bought before the min delay)" if b is None else "the copy did not fill")})
    return {"wallets": rows, "trades": tops, "eligible": len(lb_rows), "min_buys": min_buys}


def verdict(rows, chains, counts, span_s, min_trades):
    passed = [r for r in rows if r["passes"]]
    if passed:
        text = "PASS: " + "; ".join("%s (held-out %d trades, mean %+.2f %%, Bonferroni lower %+.2f %%)" % (
            r["key"], r["held"]["n"], r["held"]["mean"], r["held"]["lower"]) for r in passed[:10])
        if len(passed) > 10:
            text += "; and %d more (the held-out table)" % (len(passed) - 10)
    else:
        text = "no copy rule beats costs on held-out data"
    why = []
    if rows and all((r["held"].get("n") or 0) < min_trades for r in rows):
        why.append("none of the %d combinations had %d held-out trades: too little data to judge" % (len(rows),
                                                                                                  min_trades))
    market = [r for r in rows if r.get("beats_costs") and not r["passes"]]
    if market:                                          # the costs beaten, but not by choosing the wallets
        why.append("beats costs, but so does copying anyone: the market, not the wallets (%s)" % "; ".join(
            "%s: %s" % (r["key"], ", ".join("%s %s" % (k, r["gates"][k]["value"]) for k in SKILL_GATES
                                           if not r["gates"][k]["ok"])) for r in market[:6]) + (
            "; and %d more" % (len(market) - 6) if len(market) > 6 else ""))
    if not passed:                                      # what these data could have found at all
        mdes = [(r["held"].get("mde"), r["key"]) for r in rows if r["held"].get("mde") is not None and
                (r["held"].get("n") or 0) >= min_trades]
        if mdes:
            m, k = min(mdes)
            why.append("the smallest edge these data could have shown: %+.1f %% a copy (%s; Bonferroni z x SE) - a "
                       "real edge under it would read as no pass: too little data, not proof that copying fails"
                       % (m, k))
    nc = counts.get("coins") or 0
    lost = collections.Counter({k: v for k, v in (counts.get("unusable") or {}).items() if k != "a probe only"})
    lost.update(counts.get("partial_why") or {})
    if nc and sum(lost.values()) / nc > 0.02:          # the drops and cuts hit the busy coins (the pumps) first
        te = counts.get("tape_ext") or {}
        cont = ""
        if te.get("extended"):
            cont = "; %d of the cut ones continued on the bot's tape: median +%s s, %d to their planned window's end " \
                   "(judged there as uncut ones), the copies still only of buys before the cut" % (
                       te["extended"], te.get("added_s_median"), te.get("to_window_end") or 0)
        if counts.get("before_tapes"):
            cont += "; the %d created before the downloaded tapes start are left out by their create time alone, " \
                    "of both parts alike" % counts["before_tapes"]
        why.append("%d of %d coins dropped or cut short (%s): the caps, cuts and drops hit busy coins more often, so "
                   "what is missing depends on how the coins did (a cut coin's window end is blind)%s" % (
                       sum(lost.values()), nc, ", ".join("%s %d" % kv for kv in lost.most_common()), cont))
    wins = counts.get("windows") or {}
    if len(wins) > 1:
        why.append("coins fetched with different windows (%s): their window ends differ" % ", ".join(
            "%s %d" % kv for kv in sorted(wins.items())))
    for r in passed:
        p = (r["random_sets"] or {}).get("p")
        if p is not None and p > 0.05:
            why.append("%s: random wallet sets of the same size did as well (p %.2f): the edge would be the coins' "
                       "early minutes, not the wallets" % (r["key"], p))
        if (r["top_wallet_share"] or 0) > 0.5:
            why.append("%s rests mostly on one wallet (%.0f %% of its trades; without it %s %%)" % (
                r["key"], 100 * r["top_wallet_share"], "-" if r["mean_without_top_wallet"] is None else
                "%+.2f" % r["mean_without_top_wallet"]))
    tk = counts.get("tx_kinds") or {}
    ntx = sum(v for v in tk.values() if isinstance(v, int))
    bad = (tk.get("undecodable") or 0) + (tk.get("missing") or 0)
    if ntx and bad / ntx > 0.01:
        why.append("%d of %d transactions undecodable or missing (%.1f %%): curves with holes" % (bad, ntx,
                                                                                               100.0 * bad / ntx))
    pa = counts.get("paths") or {}
    ntr = sum(v for v in pa.values() if isinstance(v, int))
    if ntr and (pa.get("fallback") or 0) / ntr > 0.01:
        why.append("%d of %d trades from the balances fallback (no event decoded): their amounts and reserves are "
                   "less sure" % (pa["fallback"], ntr))
    ch = [sum(cv.chain[0] for cv in chains), sum(cv.chain[1] for cv in chains)]
    if ch[1] and ch[0] / ch[1] < 0.99:
        why.append("only %.1f %% of consecutive trades chain (reserves before + SOL = after): trades are missing or "
                   "out of order" % (100.0 * ch[0] / ch[1]))
    if span_s < DAYS_FOR_VERDICT * 86400:
        why.append("only %.1f h of coins (under %g days): every number here is descriptive, not a verdict" % (
            span_s / 3600.0, DAYS_FOR_VERDICT))
    return {"pass": [r["key"] for r in passed], "text": text, "why": why}


# ---------------------------------------------------------------- the report

def _p(x, nd=2):
    return "-" if x is None else ("%+." + str(nd) + "f") % x


def _md(s):
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def tape_text(tp, caps=None, max_tx=None):
    """The report's line on the tape continuation (THE CURVE): the cut coins, how many continued and by how much, the
    ones with no tape reading after their cut, why the others were not, the readings, the slot time, and the copies
    it touched (held-out, every copy of every exit). None when no coin was cut short."""
    tp = tp or {}
    if not tp.get("cut"):
        return None
    cap = (" (caps: %s)" % ", ".join("%s transactions %d" % kv for kv in sorted((caps or {}).items()))) if caps else ""
    if max_tx is not None:
        cap += " (the study's N: %s transactions)" % max_tx
    if not tp.get("tapes"):
        return ("**Tape continuation**: no --tapes given: the %d coins cut short at covered_to%s end blind there "
                "(x0.7, the blind-share gate)." % (tp["cut"], cap))
    nc = tp.get("not_continued") or {}
    text = ("**Tape continuation** (a coin cut short at covered_to continued on the bot's own tape of the mint, "
            "joined by slot, placed on the chain's clock by a fit of its slot time: median %s s a slot, %s): %d coins "
            "cut short%s, %d continued (median +%s s, p90 +%s s; %d to their planned window's end, %d ended "
            "earlier by the tape's own coverage, blind there: %s; %d completed on the tape; %d flat: no change after "
            "the cut while watched), %d with no tape reading after their cut; not continued: %s · %d readings joined, "
            "%d odd ones "
            "skipped (never priced, filled or exited on), %d the same state again, %d older slots, %d without a "
            "slot · a trade with no reserves cut %d more (never continued)" % (
                tp.get("slot_s_median") if tp.get("slot_s_median") is not None else "-",
                ", ".join("%s %d" % kv for kv in sorted((tp.get("fit") or {}).items())) or "no fit",
                tp["cut"], cap, tp.get("extended") or 0, tp.get("added_s_median"), tp.get("added_s_p90"),
                tp.get("to_window_end") or 0, (tp.get("extended") or 0) - (tp.get("to_window_end") or 0),
                ", ".join("%s %d" % kv for kv in sorted((tp.get("end_why") or {}).items())
                          if kv[0] != "window end") or "-",
                tp.get("completed") or 0, tp.get("flat") or 0, tp.get("no_readings_after_cut") or 0,
                ", ".join("%s %d" % kv for kv in sorted(nc.items())) or "none", tp.get("joined") or 0,
                tp.get("odd") or 0, tp.get("unchanged") or 0, tp.get("older") or 0, tp.get("no_slot") or 0,
                tp.get("no_reserves_cut") or 0))
    cp = tp.get("copies") or {}
    if cp:
        text += " · held-out copies on the tape part (filled there / filled on the chain and sold there / blind, of " \
                "n): " + "; ".join("%s %d / %d / %d of %d" % (
                    ex, v["held"]["filled_on_tape"], v["held"]["exited_on_tape"], v["held"]["blind"], v["held"]["n"])
                    for ex, v in cp.items())
    bp = tp.get("by_part") or {}
    if bp:
        text += " · by part (cut / continued / not: why): " + "; ".join("%s %d / %d / %s" % (
            part, v["cut"], v["continued"], ", ".join("%s %d" % kv for kv in sorted(v["not_continued"].items()))
            or "none") for part, v in sorted(bp.items()))
    return text + "."


def markdown(rep):
    out = ["## Copy-trading study (memebot/copystudy.py)", ""]
    v = rep.get("verdict") or {}
    out.append("**Verdict: %s**" % v.get("text", "no copy rule beats costs on held-out data"))
    for w in v.get("why") or []:
        out.append("- %s" % _md(w))
    out.append("")
    d, st, co = rep.get("data") or {}, rep.get("settings") or {}, rep.get("coins") or {}
    if co:
        tk, pa, tg = d.get("tx_kinds") or {}, d.get("paths") or {}, d.get("cpi_tags") or {}
        ob = d.get("other_cap_by_part") or {}           # the other cap's coins by part (other_cap_by_part)
        out.append("**Data**: %d coins with their chain trades (%d complete, %d cut short%s; %d more unusable%s; %d on "
                   "the given tapes%s%s), created %s → %s · split at %s: first part %.1f h (%d coins), held-out %.1f h "
                   "(%d coins), %d left out around the split · %d trades (median %s a coin, p90 %s): event_cpi %s "
                   "(tag little-endian %s, hash order %s), event_log %s, fallback %s · transactions: %s with a trade, "
                   "%s without, %s failed, %s undecodable, %s missing · consecutive trades whose reserves chain: %s · "
                   "the chain's create vs the tape's: median %s s (n %d) · SOL price from %s" % (
                       co["n"], co["complete"], co["n"] - co["complete"],
                       (": " + ", ".join("%s %d" % kv for kv in sorted((d.get("partial_why") or {}).items())))
                       if d.get("partial_why") else "", sum((d.get("unusable") or {}).values()),
                       (": " + ", ".join("%s %d" % kv for kv in sorted((d.get("unusable") or {}).items())))
                       if d.get("unusable") else "", co["on_tape"],
                       ("; %d created before the downloaded tapes start (%s): left out of both parts" % (
                           d.get("before_tapes") or 0, d.get("tapes_from"))) if d.get("tapes_from") else "",
                       ("; N %s: only buys among a coin's first %s transactions, %d coins read under another cap left "
                        "out%s" % (d["max_tx"], d["max_tx"], d.get("other_cap") or 0, (
                            " (by their run, quiet and busy alike; created in the first part %d, the embargo %d, the "
                            "held-out part %d%s)" % (ob.get("first", 0), ob.get("embargo", 0), ob.get("held", 0),
                                                     (", unknown %d" % ob["?"]) if ob.get("?") else ""))
                            if ob else ""))
                       if d.get("max_tx") is not None else "", st.get("since"), st.get("until"),
                       st.get("split_at"),
                       st.get("first_part_h") or 0, co["first"], st.get("held_out_h") or 0, co["held"], co["embargo"],
                       co["trades"], co["trades_median"], co["trades_p90"], pa.get("event_cpi", 0), tg.get("le", 0),
                       tg.get("sha", 0), pa.get("event_log", 0), pa.get("fallback", 0), tk.get("trade", 0),
                       tk.get("no_trade", 0), tk.get("failed", 0), tk.get("undecodable", 0), tk.get("missing", 0),
                       ("%.2f %%" % (100 * co["chain_share"])) if co.get("chain_share") is not None else "-",
                       co.get("create_offset_s_median"), co.get("create_offset_n") or 0,
                       ", ".join("%s %d" % kv for kv in sorted((st.get("sol_from") or {}).items()))))
        out.append("")
    tl = tape_text(rep.get("tape") or d.get("tape_ext"), d.get("caps"), d.get("max_tx"))
    if tl:
        out += [tl, ""]
    c = rep.get("costs") or {}
    if c:
        rt = (c.get("round_trip") or [None, None])[1] or {}
        out.append("**Copying**: a copyable buy (at least %g s after the create, not the creator's) is seen at its "
                   "own time (blockTime, a second's slots 0.4 s apart); our $%.2f order fills %g s later on the curve "
                   "after the last trade by then, with our own impact and the engine's costs (%s): a round trip at an "
                   "unchanged price %s %% at vsol %g and SOL $%.0f. Exits: %s. Wallets ranked on the first part only "
                   "(at least %d copyable buys on %d coins): %s; or %s." % (
                       st.get("min_delay_s"), st.get("order_usd") or 0, st.get("latency_s"), c.get("model"),
                       _p(rt.get("total_pct")), rt.get("vsol") or 0, rt.get("sol_usd") or 0,
                       "; ".join("%s %s" % (k, EXIT_TEXT[k]) for k in EXITS), st.get("min_buys"), st.get("min_buys"),
                       RANK_TEXT["copy"], RANK_TEXT["lb"]))
        out.append("")
    w = rep.get("wallets") or {}
    if w:
        b, cr = w["bundlers"], w["creators"]
        out.append("**Wallets**: %d traded (the creators left out: %d buys and %d sells on %d coins), %d bought: %d "
                   "buys, median %s a wallet (p90 %s, max %s); %d bought at least %d times on as many coins · %d look "
                   "like bundlers (%d buys in the create's own slot; %d never bought anywhere else) · buys by age: "
                   "%s · copyable %d (%s) · their wallet sold within the window after %d of them (its hold: median "
                   "%s s, p90 %s s)" % (
                       w["traders"], cr["buys"], cr["sells"], cr["coins"], w["buyers"], w["buys"],
                       w["buys_per_wallet"]["median"], w["buys_per_wallet"]["p90"], w["buys_per_wallet"]["max"],
                       w["repeat_wallets"], st.get("min_buys"), b["wallets"], b["buys"],
                       b["only_in_the_create_slot"], ", ".join("%s %d" % kv for kv in w["by_age"].items()),
                       w["copyable"], ", ".join("%s %d" % kv for kv in w["not_copyable"].items()) or "-",
                       w["copyable_sold_in_window"], w["wallet_hold_s"]["median"], w["wallet_hold_s"]["p90"]))
        out.append("")
    lb = rep.get("leaderboard") or {}
    if lb.get("wallets"):
        out.append("**The first part's leaderboard** (the wallets' own P&L, what a \"Top Trades\" app shows; %d "
                   "wallets with %d buys on as many coins) and what copying them made there (in-sample):" % (
                       lb["eligible"], lb["min_buys"]))
        out.append("")
        out.append("| wallet | own P&L SOL | own % | buys | coins | median buy age s | copyable | copy WS % | "
                   "copy H60 % |")
        out.append("|---|---|---|---|---|---|---|---|---|")
        for r in lb["wallets"]:
            out.append("| `%s` | %s | %s | %d | %d | %s | %d | %s | %s |" % (
                r["wallet"][:8], _p(r["sol"], 3), _p(r["pct"], 1), r["buys"], r["coins"], r["median_buy_age"],
                r["copyable"], _p(r["copy_ws_mean"]), _p(r["copy_h60_mean"])))
        out.append("")
    if lb.get("trades"):
        out.append("Its top single trades (wallet x coin) and the copy of each one's first copyable buy (WS):")
        out.append("")
        out.append("| coin | wallet | own P&L SOL | own % | first buy age s | copy WS % |")
        out.append("|---|---|---|---|---|---|")
        for r in lb["trades"]:
            out.append("| %s | `%s` | %s | %s | %s | %s |" % (_md(r["sym"]), r["wallet"][:8], _p(r["sol"], 3),
                                                            _p(r["pct"], 1), r["first_buy_age"],
                                                            _p(r["copy_ws"]) if r["copy_ws"] is not None else
                                                            _md(r["copy_note"])))
        out.append("")
    tr = rep.get("tried") or {}
    rows = rep.get("combos") or []
    if rows:
        out.append("**Held-out** (%d combinations: ranking x top K x exit; %s; every one judged once, on the copier's "
                   "book: one copy a coin, at most %s open at once; MDE: the smallest mean its bound could clear):" % (
                       tr.get("combos") or 0, tr.get("bonferroni"), st.get("max_open")))
        out.append("")
        out.append("| combination | wallets (traded) | n | coins (hours) | win | mean % | median % | 95 % CI | "
                   "Bonferroni lower | MDE % | hours up | +2 s % | busiest wallet | first part % | vs all % | random "
                   "sets % (p) | same-age coin diff % | on the tape: fill / exit | PASS / failed |")
        out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in rows:
            h = r["held"]
            rs, mc = r["random_sets"] or {}, r["matched_coin"] or {}
            ci = h.get("ci95")
            out.append("| %s | %d (%d) | %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s "
                       "| %s |"
                       % (r["key"], r["selected"], r["wallets_traded"], h.get("n") or 0,
                          "%s (%s)" % (h.get("coins") or 0, h.get("hours") or 0),
                "-" if h.get("win") is None else "%.0f %%" % (100 * h["win"]), _p(h.get("mean")), _p(h.get("median")),
                "-" if not ci else "%s … %s" % (_p(ci[0]), _p(ci[1])), _p(h.get("lower")), _p(h.get("mde")),
                "-" if h.get("hours_up") is None else "%.0f %%" % (100 * h["hours_up"]), _p(r["lat2_mean"]),
                "-" if r["top_wallet_share"] is None else "%.0f %%" % (100 * r["top_wallet_share"]),
                _p(r["first"].get("mean")), _p(r["vs_all"]),
                "-" if rs.get("mean") is None else "%s (%.2f)" % (_p(rs["mean"]), rs["p"]), _p(mc.get("mean_diff")),
                "%d / %d" % (r.get("tape_fill") or 0, r.get("tape_exit") or 0),
                "**PASS**" if r["passes"] else ", ".join(k for k, g in r["gates"].items() if not g["ok"])))
        out.append("")
    bl = rep.get("baselines") or {}
    if bl.get("all_wallets"):
        out.append("**Baselines**: (1) copy every wallet's copyable buys: %s · BASE-A, every held-out coin at a fixed "
                   "age (a plain fixed-age buy, not the copier's first-N rule: a coin continued on its tape may be "
                   "entered on its tape part): %s." % (
                       "; ".join("%s held-out %s %% (n %d), first part %s %%" % (
                           ex, _p(v["held"].get("mean")), v["held"].get("n") or 0, _p(v["first"].get("mean")))
                           for ex, v in bl["all_wallets"].items()),
                       "; ".join("%s %s %% (n %d)" % (r["key"][7:], _p(r["held"].get("mean")), r["held"].get("n") or 0)
                                 for r in bl.get("base_a") or [])))
        out.append("")
    u = rep.get("universe") or {}
    if u:
        out.append("**Whom it can judge**: %s coins fetched of %s watched on the tapes%s · %d of %d wallets that bought "
                   "could be judged (%s: at least %s copyable first-part buys on as many coins; sampling coins favours "
                   "busy wallets, a no-pass says nothing of the others)." % (
                       u.get("coins_fetched"), "-" if u.get("watched_on_tapes") is None else u["watched_on_tapes"],
                       "" if u.get("sampled_share") is None else " (%.1f %%)" % (100 * u["sampled_share"]),
                       u.get("eligible") or 0, u.get("buyers") or 0,
                       "-" if u.get("eligible_share") is None else "%.1f %%" % (100 * u["eligible_share"]),
                       st.get("min_buys")))
        out.append("")
    if rep.get("limits"):
        out += ["<details><summary>Honest limits</summary>", ""]
        out += ["- %s" % _md(x) for x in rep["limits"]]
        out += ["", "</details>", ""]
    out += ["_Paper on paper: the chain's own trades replayed with the engine's costs and our latency. A pass on the "
            "held-out part is a hint, not a promise. Not financial advice._", ""]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- command line

def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description="Meme Bot copy-trading study: copying wallets judged on held-out coins "
                                             "(paper).")
    ap.add_argument("--trades", required=True, help="a folder of wallets.py's trades files (subfolders too)")
    ap.add_argument("--tapes", help="a folder of tapes (the create lines, SOL's price): optional")
    ap.add_argument("--split", type=float, default=0.7, help="the first part's share of the create-time range")
    ap.add_argument("--embargo-s", type=float, default=900.0, help="coins created this close before the split are "
                                                                   "left out")
    ap.add_argument("--latency-s", type=float, default=1.5, help="from the copied buy to our fill (and from its sell "
                                                                 "to ours)")
    ap.add_argument("--min-delay-s", type=float, default=2.0, help="a buy this soon after the create is not copyable")
    ap.add_argument("--min-buys", type=int, default=5, help="a wallet needs this many copyable first-part buys on as "
                                                            "many coins")
    ap.add_argument("--balance", type=float, default=85.0, help="the book an order is position_pct of")
    ap.add_argument("--order-usd", type=float, default=None, help="the order in $ (default position_pct x balance)")
    ap.add_argument("--min-trades", type=int, default=15)
    ap.add_argument("--ks", default="5,20,100", help="the top K wallets tried, comma separated")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--boot", type=int, default=2000, help="bootstrap resamples")
    ap.add_argument("--random-sets", type=int, default=200, help="random wallet sets drawn per combination")
    ap.add_argument("--config", default=bot.CONFIG, help="the settings (default memebot/config.json)")
    ap.add_argument("--out", help="write the report (JSON) here")
    ap.add_argument("--md", help="append the Markdown summary to this file (e.g. $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--looks", help="a folder of the earlier runs' reports (copystudy*.json): each is a look at "
                                    "held-out data the Bonferroni bound must cover")
    ap.add_argument("--max-tx", type=int, default=wallets.DEFAULTS["max_tx"],
                    help="the copier's N, the fetch's --max-tx (only buys among a coin's first N transactions): a coin "
                         "read only under another cap is left out (default %(default)s)")
    a = ap.parse_args(argv)
    if not 0.1 <= a.split <= 0.95:
        ap.error("--split between 0.1 and 0.95")
    try:
        ks = [int(x) for x in str(a.ks).split(",") if x.strip()]
    except ValueError:
        ap.error("--ks: whole numbers, comma separated (got %r)" % a.ks)
    if not ks or min(ks) < 1:
        ap.error("--ks: at least one K of 1 or more")
    for name in ("latency_s", "min_delay_s", "embargo_s"):
        if not (getattr(a, name) >= 0 and math.isfinite(getattr(a, name))):
            ap.error("--%s must be 0 or more" % name.replace("_", "-"))
    if a.min_buys < 1 or a.min_trades < 1:
        ap.error("--min-buys and --min-trades must be 1 or more")
    if a.max_tx < 1:
        ap.error("--max-tx must be 1 or more")
    for k in ("MEMEBOT_LIVE", "MEMEBOT_FEEDS", "MEMEBOT_REC"):    # never online, never a tape of its own
        os.environ[k] = "0"
    rep = run(a.trades, a.tapes, a.split, a.embargo_s, a.latency_s, a.min_delay_s, a.min_buys, a.balance, a.order_usd,
              a.min_trades, ks, a.seed, max(0, a.boot), max(0, a.random_sets), bot.load_config(a.config),
              out=lambda s: print(s, file=sys.stderr), looks_dir=a.looks, max_tx=a.max_tx)
    out(rep["markdown"])
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(study.json_safe(rep), fh, indent=1, allow_nan=False, ensure_ascii=False)
    if a.md:
        with open(a.md, "a", encoding="utf-8") as fh:
            fh.write(rep["markdown"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
