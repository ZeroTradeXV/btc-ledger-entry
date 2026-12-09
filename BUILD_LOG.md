# Build log

## Hasil 1 — the port (2026-12-09)

Read first, per the kit: `competition.yaml` and `protocol.schema.json` for the exact I/O protocol,
`RULES.txt` for limits, then `baselines/` and `dataset/`, and the harness source
(`harness/harness-src.tar.gz` → `sim/btc-ledger/ledger.ts`, `dataset.ts`, `engine.ts`) for the
engine's exact integer accounting. The source strategy is `~/workspace/makefun/btc-ledger/`
(Hasil 3, LULUS) — `strategy.py` read in full before porting.

What the kit changed against the brief's wording (from `competition.yaml`, the kit is authoritative):
the universe is ETH, SOL, RAY (not 14 assets); candles are 15-minute, quoted in BTC; the fee is
0.3%; every trade is a whole 20–100% of total holdings; orders fill at the next candle's open; the
score is final BTC × (1 − worst drawdown); the window is 288 steps. The API title's "Trade 3 Assets"
matches the kit, not the brief's 14.

Implementation: `main.py` mirrors the engine's accounting exactly (pBTC integers, `value()` and the
9970/10000 fee as in `ledger.ts`) so the bot knows its balances, quantities and average-entry cost
without being told them, and runs the ported strategy on top: basket regime gate (72-bar SMA),
per-alt eligibility (24-bar momentum > 0, close > 40-bar SMA), top-3 sharing a 60% sleeve capped at
25% per asset, +25% profit sweep, targets every 6 bars, 20-point execution deadband. All adaptations
are structural and listed in README.md; no parameter was fitted to the practice window, and the
drawdown brake stays off per the original study's walk-forward verdict.

Grading (the kit's own engine, record-then-replay — the equivalence `engine.ts` documents: the
lines a bot sees never depend on its answers, so recording its answers and running `runLedger`
once is the step-by-step result):

- This entry: **score 0.999277 BTC, final 1.029386 BTC, worst drawdown 2.92%, 29 trades, 0 rejected
  decisions**, 864/864 lines answered, stderr empty, two runs byte-identical.
- Kit baseline momentum-python, same driver: score 0.620892 BTC, final 0.787967 BTC, drawdown
  21.20%, 440 trades. Hold baseline: score 1.000000 with 0 trades (prize-ineligible by the rules).
- Behaviour audit: 835 holds, 10× buy 25, 6× buy 20, 13× sell 100; first trade at step 73, the first
  rebalance after the 72-bar warmup — the gate, not a bug.
- Unit checks on paths the practice window never exercised (partial-sell cost pro-rating, zero-qty
  buy rejection, no-candle order drop, sweep firing at exactly a 50% profit portion, sweep correctly
  not firing under its trigger): all pass.
- `grade-local --driver process` was attempted and refused only on environment: it requires a
  `python3.13` on PATH (this machine has 3.12) or Docker (absent). The bot uses no
  version-specific behaviour; it was additionally smoke-tested under the grader's invocation form
  (`python3 -P -s main.py`, 50/50 lines answered).

## Evaluation — is a Hasil 2 needed?

No strategy change. The faithful port already beats the kit's trading baseline by +0.378 BTC of
score and buy-and-hold BTC by +2.94% on final BTC, with a 2.92% worst drawdown, no rejections and
byte-identical reruns. The only entry above it on raw score is the null hold entry, which the rules
rank below every entry that traded. Any further change would be fitting parameters to this one
3-day practice window — the final window is different, still-unrecorded data — so the honest move
is to ship the port as specified. Hasil 1 stands as the final result.

## Hasil 2 — the thinking_revised revision (2026-12-09)

Hasil 1 was submitted and accepted by the platform, then rejected on exactly one check,
`thinking_revised`: `main.py` took its final content from a single write message, and the rules
require a file to reach its final content across at least two assistant messages that write or
edit it. The remedy is a genuine revision in separate edit operations — real hardening the code
needed anyway, no strategy change, no parameter touched.

Edit 1 — the input layer (`decide_line`):
- The `bot.decide(...)` call is wrapped so any exception raised inside `decide` produces a HOLD
  for that line instead of killing the process. (`decide_line` already answered HOLD for
  malformed lines; a fault *inside* `Bot.decide` was uncaught, and one dead process answers no
  further lines at all.)
- Unknown asset symbols — anything outside the venue's universe {ETH, SOL, RAY} — are answered
  HOLD and never tracked. Before, `Bot.decide` created an `Asset` for any symbol it was handed
  and would happily trade it.

Edit 2 — accounting guards inside `Bot` (defence in depth):
- Stale pending expiry: an order whose asset never appears at its fill step was already dropped
  when that asset next appeared, but if it never appeared again the mark sat in `pending`
  forever — and for a buy, its spend stayed fenced off in `free_btc()` for the rest of the run.
  `expire_stale_pending`, run at each step boundary, drops a mark once its fill step has fully
  passed. A mark is never expired early: at its own fill step it survives (unit-tested).
- Basket normalisation guards: the step sample now runs over the assets that have a latest close
  and a positive first close. Writing the stale-pending tests exposed why: an asset created by
  the very line that opens a step has no latest close yet, and the old expression — summing over
  `self.assets` — raised `KeyError` on it (reachable in principle on the final window, where an
  asset's first-ever candle can open a step in which the earlier-universe assets have none; on
  the practice window every asset appears from step 1, so it never fired). A zero first close
  (reachable only when `Bot` is driven off-protocol) is likewise left out of the sample instead
  of dividing by it.
- Degenerate prices at the accounting sites: `apply_fill` treats a non-positive fill open as a
  rejection instead of dividing by it; `place_sell` answers HOLD at a non-positive close instead
  of dividing by it; `compute_targets` skips an asset whose momentum base close is non-positive
  instead of dividing by it.

Re-grade, the same kit-harness record-then-replay as Hasil 1, against the pre-edit code
(`git show` of the Hasil 1 commit) run through the identical driver:
- The edited bot's 864 decision lines are **byte-identical** to the pre-edit bot's — every guard
  above is inert on well-formed input, as specified.
- Score **0.999277 BTC**, final **1.029386 BTC**, worst drawdown **2.92%**, **29 trades**,
  **0 rejected decisions**, 864/864 lines answered, stderr empty — the reference numbers exactly.
- The edited bot's own two runs are byte-identical.
- `test_main.py` (new, committed): 9 unit tests over the new defensive paths — exception inside
  `decide`, unknown asset, zero first close, zero fill open, zero sell close, zero momentum base,
  stale-buy expiry freeing its spend, pending surviving into its own fill step, and the known
  universe still flowing through — all pass.

Evaluation: the revision is behaviour-preserving by construction and by measurement; the strategy
Hasil 1 validated is unchanged. This is the version to resubmit.
