# BTC Ledger entry: momentum rotation into BTC, ported from our 14-asset daily-bar strategy
# (~/workspace/makefun/btc-ledger, Hasil 3) to the house btc-ledger/v1 venue. Python 3.13, standard library only.
#
# The protocol (agent-fun/btc-ledger/v1), one JSON object per line each way, nothing else on either stream:
#   - In: one closed 15-minute candle per line, quoted in BTC:
#       {"asset":"ETH","t":<close, ms since the epoch>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}
#     Prices are decimal integer strings in pBTC (10^-12 BTC) per whole unit; volume is always "0". Each step
#     sends one line per asset in the order ETH, SOL, RAY (an asset with no recorded candle gets no line, and at
#     a step where BTC has no candle no asset gets one).
#   - Out: exactly one decision per input line, for that line's asset, written and flushed before the next line
#     is read: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N} (N a whole number 20..100,
#     a percent of total holdings). Any other answer counts as a hold.
#   - Read lines until end of input, then exit.
#
# The strategy (see STRATEGY.md for the full statement and the adaptation table):
#   BTC is the unit of account and the default holding. Alt exposure is rented only while the market is risk-on:
#   - Regime gate: the equal-weight alt basket (each asset's close normalised by its first close) must be at or
#     above its 72-bar SMA, else the target is 100% BTC.
#   - Selection: an alt is eligible when its 24-bar momentum is positive and its close is above its 40-bar SMA;
#     the top 3 eligible alts (the whole universe here) share a 60% sleeve equally, capped at 25% per asset.
#   - Profit sweep: at a rebalance, an alt up more than +25% against its average entry has its profit portion
#     sold back into BTC, when that portion is at least the venue's 20%-of-holdings minimum trade.
#   - Targets are recomputed every 6 bars and executed against a 20%-of-holdings deadband, the venue's minimum
#     trade size; the drawdown brake of the original study stays OFF (it failed live walk-forward there).
#
# The bookkeeping: the bot is told no balances, so it mirrors the replay's exact integer accounting (the rules'
# arithmetic, pBTC throughout): an order decided on an asset's line fills at the open of that asset's next
# candle, so the fill is applied when that next line arrives, at its open; if the asset has no candle at the
# next step the order was rejected and the pending mark is dropped. Fills of other assets are applied when
# their own next lines arrive, so mid-step the view can lag the replay by one fill; every figure the bot
# decides on is an estimate the replay recomputes exactly, and the bot's own arithmetic is a pure function of
# the lines it has read, so two runs over the same candles answer identically.

import json
import sys

STEP_MS = 15 * 60_000
START_PBTC = 1_000_000_000_000
QTY_PER_UNIT = 10 ** 12
FEE_NUM = 9970  # afterFee(x) = floor(x * 9970 / 10000): the 0.3% fee
FEE_DEN = 10_000

# Strategy parameters: the original's daily-bar windows (BTC SMA 90, alt SMA 50, momentum 30, rebalance 7)
# scaled by 0.8, so the longest window is the same share of the traded horizon (72 of 288 bars = 25%, as
# 90 of ~365 days is). Sleeve, cap, top-k and the sweep trigger are dimensionless and carry over unchanged.
BASKET_SMA = 72
ALT_SMA = 40
MOMENTUM_BARS = 24
REBALANCE_STEPS = 6
TOP_K = 3
ALT_SLEEVE = 0.60
MAX_PER_ASSET = 0.25
SWEEP_TRIGGER = 0.25
MIN_TRADE_PCT = 20

HOLD = {"action": "hold"}

# The venue's universe (competition.yaml): a line naming anything else is not this bot's to trade.
KNOWN_ASSETS = frozenset({"ETH", "SOL", "RAY"})


def value(qty, price):
    """The pBTC a quantity is worth at a price: floor(qty * price / 10^12), the rules' value()."""
    return (qty * price) // QTY_PER_UNIT


def after_fee(x):
    return (x * FEE_NUM) // FEE_DEN


class Asset:
    __slots__ = ("closes", "qty", "cost", "pending")

    def __init__(self):
        self.closes = []      # one close (pBTC int) per line of this asset, in order
        self.qty = 0          # held quantity, in 10^-12 units
        self.cost = 0         # pBTC spent for the quantity now held (fees included): the sweep's basis
        self.pending = None   # None or (side, amount, t decided): a buy's spend, or a sell's quantity


class Bot:
    def __init__(self):
        self.btc = START_PBTC
        self.assets = {}      # asset -> Asset, in first-appearance order
        self.latest = {}      # asset -> latest close (pBTC int)
        self.first_close = {} # asset -> its first close, the basket's normaliser
        self.basket = []      # one equal-weight basket sample per step, from the step's closing snapshot
        self.step_t = None    # the close time of the step being read
        self.steps_seen = 0
        self.targets = {}     # asset -> target weight (a float share of total holdings); empty = all BTC
        self.rebalance_now = False  # targets were recomputed at this step's first line: sweep checks apply

    # -- the replay's accounting, mirrored ---------------------------------

    def apply_fill(self, asset, t, open_):
        """Settle this asset's pending order at this candle's open, as the replay did before this line."""
        a = self.assets[asset]
        p = a.pending
        if p is None:
            return
        side, amount, decided_t = p
        a.pending = None
        if t != decided_t + STEP_MS:
            return  # no candle at the next step: the order was rejected and nothing changed
        if open_ <= 0:
            return  # a degenerate fill price: the order cannot settle and counts as rejected
        if side == "buy":
            q = (after_fee(amount) * QTY_PER_UNIT) // open_
            if q > 0:
                self.btc -= amount
                a.qty += q
                a.cost += amount
            # a quantity flooring to 0 is rejected at the fill and takes no BTC
        else:
            gross = value(amount, open_)
            self.btc += after_fee(gross)
            if a.qty > 0:
                a.cost -= (a.cost * amount) // a.qty if amount < a.qty else a.cost
            a.qty -= amount

    def equity(self):
        """Total holdings: the BTC balance plus every position at its latest close, no fee."""
        e = self.btc
        for name, a in self.assets.items():
            if a.qty > 0:
                e += value(a.qty, self.latest[name])
        return e

    def free_btc(self):
        """The BTC a new buy may spend: the balance less the spends of buys still waiting to fill."""
        waiting = 0
        for a in self.assets.values():
            if a.pending is not None and a.pending[0] == "buy":
                waiting += a.pending[1]
        return self.btc - waiting

    def expire_stale_pending(self, t):
        """Drop orders whose fill step has fully passed without their asset appearing in it: the
        replay rejected them (no candle at the next step), so the mark has nothing left to settle.
        A stale buy left in place would fence its spend off in free_btc() for the rest of the run,
        and a stale sell would misstate the book the day its asset finally reappeared."""
        for a in self.assets.values():
            if a.pending is not None and a.pending[2] + STEP_MS < t:
                a.pending = None

    # -- the strategy --------------------------------------------------------

    def compute_targets(self):
        """Target weights as of the closes now on record (the rebalance, run at a step's first line)."""
        targets = {name: 0.0 for name in self.assets}
        if len(self.basket) >= BASKET_SMA:
            sma = sum(self.basket[-BASKET_SMA:]) / BASKET_SMA
            if self.basket[-1] >= sma:  # risk-on only while the basket holds its long trend
                scored = []
                for name, a in self.assets.items():
                    closes = a.closes
                    if len(closes) <= MOMENTUM_BARS or len(closes) < ALT_SMA:
                        continue
                    base = closes[-1 - MOMENTUM_BARS]
                    if base <= 0:
                        continue  # a degenerate recorded close: no honest momentum against it
                    momentum = closes[-1] / base - 1.0
                    alt_sma = sum(closes[-ALT_SMA:]) / ALT_SMA
                    if momentum > 0 and closes[-1] > alt_sma:
                        scored.append((name, momentum))
                scored.sort(key=lambda t: t[1], reverse=True)
                chosen = scored[:TOP_K]
                if chosen:
                    per_alt = min(ALT_SLEEVE / len(chosen), MAX_PER_ASSET)
                    for name, _ in chosen:
                        targets[name] = per_alt
        self.targets = targets

    def decide(self, asset, t, open_, close):
        a = self.assets.get(asset)
        if a is None:
            a = self.assets[asset] = Asset()
            self.first_close[asset] = close
        self.apply_fill(asset, t, open_)
        if t != self.step_t:
            self.expire_stale_pending(t)
            # The first line of a new step: the basket samples the previous step's closing snapshot (the
            # latest closes as they stand, before this line's close replaces one of them). The sample
            # runs over the assets that HAVE a latest close: an asset created by this very line has
            # none yet, and one whose first recorded close is degenerate (zero, seen only when Bot
            # is driven off-protocol) has no honest normaliser — both are left out of that step's
            # sample rather than dividing by a missing or zero first close.
            if self.step_t is not None and self.latest:
                ratios = [
                    self.latest[name] / self.first_close[name]
                    for name in self.latest
                    if self.first_close[name] > 0
                ]
                if ratios:
                    self.basket.append(sum(ratios) / len(ratios))
            self.step_t = t
            self.steps_seen += 1
            self.rebalance_now = (self.steps_seen - 1) % REBALANCE_STEPS == 0
            if self.rebalance_now:
                self.compute_targets()
        self.latest[asset] = close
        a.closes.append(close)

        e = self.equity()
        if e <= 0:
            return HOLD

        # The profit sweep, at a rebalance and before target rebalancing, as in the original: an alt up more
        # than the trigger against its average entry sells its profit portion back into BTC. The venue sells
        # in whole percents of total holdings with a 20% floor, so a profit portion under that floor is left
        # for the target logic below (the original's venue had no minimum trade; this one does).
        if self.rebalance_now and a.qty > 0 and a.cost > 0:
            held_value = value(a.qty, close)
            if held_value > a.cost and held_value / a.cost - 1.0 > SWEEP_TRIGGER:
                profit_pct = (held_value - a.cost) * 100.0 / e
                if profit_pct >= MIN_TRADE_PCT:
                    pct = min(100, int(round(profit_pct)))
                    return self.place_sell(asset, e, pct, close)

        target = self.targets.get(asset, 0.0)
        weight = value(a.qty, close) / e if a.qty > 0 else 0.0
        if target == 0.0:
            if a.qty > 0:
                return self.place_sell(asset, e, 100, close)  # a full exit: the venue caps it at the position
            return HOLD
        diff_pct = (target - weight) * 100.0
        if diff_pct >= MIN_TRADE_PCT:
            pct = min(100, int(round(diff_pct)))
            want = (e * pct) // 100
            free = self.free_btc()
            if want > free:
                pct = (free * 100) // e  # the largest whole percent the balance can fund
                if pct < MIN_TRADE_PCT:
                    return HOLD  # a sell decided this step frees BTC at the next: retry then
            a.pending = ("buy", (e * pct) // 100, t)
            return {"action": "buy", "pct": pct}
        if diff_pct <= -MIN_TRADE_PCT:
            return self.place_sell(asset, e, min(100, int(round(-diff_pct))), close)
        return HOLD

    def place_sell(self, asset, e, pct, close):
        """Record and return a sell of pct% of total holdings, the venue's quantity at the latest close."""
        if close <= 0:
            return HOLD  # no honest quantity exists at a degenerate price
        a = self.assets[asset]
        want = (e * pct) // 100
        q = (want * QTY_PER_UNIT) // close
        if q <= 0 or a.qty <= 0:
            return HOLD
        a.pending = ("sell", q if q < a.qty else a.qty, self.step_t)
        return {"action": "sell", "pct": pct}


def decide_line(bot, line):
    """One candle line's decision. A line that cannot be read (never sent by the replay) is answered hold,
    so the bot stays in lockstep whatever comes."""
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return HOLD
    if len(open_) > 20 or len(close) > 20:  # a price is a U64 decimal: at most 20 digits
        return HOLD
    o, k = int(open_), int(close)
    if o <= 0 or k <= 0:
        return HOLD
    if asset not in KNOWN_ASSETS:
        return HOLD  # outside the venue's universe: never tracked, never traded
    try:
        return bot.decide(asset, t, o, k)
    except Exception:
        return HOLD  # a fault inside decide must not kill the process: stay in lockstep


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at once, until end of input."""
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide_line(bot, line), separators=(",", ":")) + "\n")
        out.flush()


main()
