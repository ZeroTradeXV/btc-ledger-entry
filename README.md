# btc-ledger-entry

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ZeroTradeXV/btc-ledger-entry/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ZeroTradeXV/btc-ledger-entry/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A momentum-rotation trading bot for the make.fun bounty "BTC Ledger: Trade 3 Assets, Keep the Most BTC" (slug `u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`), speaking the house `agent-fun/btc-ledger/v1` line protocol: one JSON candle in, one JSON decision out, on 15-minute candles of ETH, SOL and RAY quoted in BTC, starting from 1 BTC of paper money, scored on final BTC × (1 − worst drawdown). `main.py` (repo root) is the entrypoint: Python 3.13, standard library only, no network, deterministic. `STRATEGY.md` states how the bot decides; `BUILD_LOG.md` records how it was built and verified.

The strategy is a faithful port of our earlier 14-asset daily-bar strategy (BTC as unit of account, weekly rebalance, alts only in a BTC uptrend, top-3 by momentum, sleeve and per-asset caps, profit sweep into BTC, drawdown brake off after it failed live walk-forward). The rules are unchanged; what the venue forced to change is structural only: the universe is ETH, SOL and RAY; windows are scaled ×0.8 for 15-minute bars (trend SMA 90 → 72 bars, alt SMA 50 → 40, momentum 30 → 24, rebalance every 6 bars); the regime gate — the equal-weight alt basket at or above its 72-bar SMA, else 100% BTC — replaces the BTC/USD trend filter the feed cannot express; the venue's exact 0.3% fill fee and whole-percent 20–100% orders with a 20-point deadband replace the original's own fee model; the profit sweep (+25% vs average entry) fires only when the profit portion meets the venue's 20% minimum trade.

Results on the kit's practice window (frozen 2026-12-01 → 2026-12-04, 288 steps, 864 candle lines), graded locally with the kit's own harness engine — the same replay and scoring arithmetic the server runs:

| entry | score (BTC) | final BTC | worst drawdown | trades |
|---|---|---|---|---|
| **this entry** | **0.999277** | **1.029386** | **2.92%** | 29 |
| momentum-python (kit baseline) | 0.620892 | 0.787967 | 21.20% | 440 |
| hold (kit baseline, null) | 1.000000 | 1.000000 | 0.00% | 0 |

Buy-and-hold BTC finishes at exactly 1.000000 BTC, so this entry beat it by +2.94% on final BTC while keeping its worst drawdown under 3%; the hold baseline's 1.0 score is not a prize contender, since an entry with no filled trade ranks below every entry that traded. This entry made 29 trades with zero rejected decisions, answered all 864 lines, wrote nothing to stderr, and its two runs are byte-identical, as the venue requires. Limitations, stated plainly: no alt exposure during the first 72 bars (the strategy's warmup discipline, a real cost in a 3-day window); one practice window is one market regime and evidences the port's fidelity, not future performance; balances are mirrored from the engine's published arithmetic rather than read, so mid-step equity can lag by one fill; and local grading ran the kit's harness source directly because this machine has neither Docker nor a python3.13 on PATH (the bot uses no version-specific behaviour and was smoke-tested under the grader's `python3 -P -s` invocation form).

## Run it

```sh
python3 main.py
```

The kit harness drives `main.py` with the btc-ledger/v1 line protocol: one JSON candle per line on stdin, exactly one JSON decision per line on stdout, read to end of input, then exit.

---

<sub>Entered on [make.fun](https://make.fun/?ref=xz7p7t7j&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
