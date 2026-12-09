# Strategy

The bot keeps BTC as its unit of account and its default holding, and rents alt exposure only while
the market is risk-on. It decides one candle at a time, from the closes it has seen, with no state but
its own mirrored ledger (balances, quantities, average-entry cost, one pending order per asset).

**Regime gate.** An equal-weight basket of the traded assets (each asset's close divided by its first
close, averaged) is sampled once per step. While the basket is below its 72-bar simple moving average
the target portfolio is 100% BTC: no alt exposure. Until 72 basket samples exist the bot also stays in
BTC — the warmup is inherited from the original strategy, whose 90-day trend filter likewise kept it
in BTC until the average existed.

**Selection and sizing (risk-on only).** An alt is eligible when its 24-bar momentum is positive and
its close is above its own 40-bar SMA. The top 3 eligible alts by momentum share a 60%-of-holdings alt
sleeve equally, with a hard cap of 25% of holdings per asset; any sleeve weight the cap leaves unused
falls back to BTC. With this venue's three-asset universe (ETH, SOL, RAY) the top-3 cut admits every
eligible alt, and the cap binds whenever fewer than three are eligible.

**Profit sweep.** At each rebalance, before target rebalancing, an alt whose held value is more than
+25% above its average entry cost (actual pBTC spent, fees included) sells its profit portion back
into BTC — when that portion is at least the venue's 20%-of-holdings minimum trade; a smaller profit
portion is left for the target logic, because the venue cannot sell less than 20% of holdings.

**Execution.** Targets are recomputed every 6 bars. Between the venue's constraints — one order per
asset per step, sizes in whole percents of total holdings from 20 to 100, fills at the next candle's
open — the bot trades only when a position's weight deviates from its target by at least 20 points of
holdings, buys the largest whole percent its free BTC balance funds, and exits a zero-target position
in full (a 100% sell, which the venue caps at the position, so a shrunken position can always close).
A buy that is unaffordable because a sell has not filled yet is retried on the asset's next line.

**What it never does.** It never trades before the warmup completes, never holds an alt while the
regime gate is off, and carries no drawdown brake: the brake variant of this strategy was tested in
the original study and failed live walk-forward, so it stays off and untuned here.
