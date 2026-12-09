# Unit tests for main.py's defensive paths (Hasil 2 hardening). The practice window never
# exercises these — every line there is a well-formed ETH/SOL/RAY candle — so they are driven
# directly here: a fault inside Bot.decide, an unknown asset symbol, a zero first close, a
# degenerate price at the accounting sites, and a pending order whose asset never reappears.
#
# Run: python3 -m unittest test_main -v   (standard library only, like the entry itself)

import io
import json
import sys
import unittest
from unittest import mock


class _EmptyStdin:
    # main.py runs main() at import; give it an already-exhausted stdin so the import returns.
    buffer = io.BytesIO(b"")


sys.stdin = _EmptyStdin()

import main as entry  # noqa: E402

T = 1_796_083_200_000  # the practice window's start; any grid time would do
STEP = entry.STEP_MS
HOLD = {"action": "hold"}


def line(asset, t, open_, close):
    return json.dumps({"asset": asset, "t": t, "open": str(open_), "high": str(close),
                       "low": str(open_), "close": str(close), "volume": "0"})


class TestInputLayer(unittest.TestCase):
    def test_exception_inside_decide_is_a_hold_and_the_bot_answers_on(self):
        bot = entry.Bot()
        with mock.patch.object(entry.Bot, "decide", side_effect=RuntimeError("boom")):
            self.assertEqual(entry.decide_line(bot, line("ETH", T, 100, 100)), HOLD)
        # The fault is behind it: the next line is answered normally, still in lockstep.
        answer = entry.decide_line(bot, line("ETH", T, 100, 100))
        self.assertIn(answer["action"], ("hold", "buy", "sell"))

    def test_unknown_asset_is_a_hold_and_never_tracked(self):
        bot = entry.Bot()
        self.assertEqual(entry.decide_line(bot, line("DOGE", T, 100, 100)), HOLD)
        self.assertNotIn("DOGE", bot.assets)
        self.assertNotIn("DOGE", bot.latest)
        self.assertEqual(bot.assets, {})

    def test_known_assets_still_flow_through(self):
        bot = entry.Bot()
        for symbol in ("ETH", "SOL", "RAY"):
            answer = entry.decide_line(bot, line(symbol, T, 100, 100))
            self.assertIn(answer["action"], ("hold", "buy", "sell"))
        self.assertEqual(set(bot.assets), {"ETH", "SOL", "RAY"})


class TestAccountingGuards(unittest.TestCase):
    def test_zero_first_close_is_left_out_of_the_basket(self):
        bot = entry.Bot()
        bot.decide("ETH", T, 100, 0)      # a degenerate first close, driven off-protocol
        bot.decide("SOL", T, 100, 50)
        bot.decide("ETH", T + STEP, 100, 10)  # the new step samples the basket: no ZeroDivisionError
        self.assertEqual(bot.basket, [1.0])   # only SOL's honest ratio (50/50) was sampled

    def test_apply_fill_at_a_zero_open_counts_as_rejected(self):
        bot = entry.Bot()
        a = entry.Asset()
        a.pending = ("buy", 500, T)
        bot.assets["ETH"] = a
        bot.apply_fill("ETH", T + STEP, 0)
        self.assertIsNone(a.pending)
        self.assertEqual(bot.btc, entry.START_PBTC)
        self.assertEqual(a.qty, 0)

    def test_place_sell_at_a_zero_close_is_a_hold_and_records_nothing(self):
        bot = entry.Bot()
        a = entry.Asset()
        a.qty = entry.QTY_PER_UNIT
        bot.assets["ETH"] = a
        self.assertEqual(bot.place_sell("ETH", entry.START_PBTC, 50, 0), HOLD)
        self.assertIsNone(a.pending)

    def test_momentum_against_a_zero_base_close_skips_the_asset(self):
        bot = entry.Bot()
        a = entry.Asset()
        a.closes = [100] * 48
        a.closes[len(a.closes) - 1 - entry.MOMENTUM_BARS] = 0  # the momentum base close
        bot.assets["ETH"] = a
        bot.basket = [1.0] * entry.BASKET_SMA  # basket at its SMA: the gate is open
        bot.compute_targets()  # must not raise ZeroDivisionError
        self.assertEqual(bot.targets["ETH"], 0.0)


class TestStalePending(unittest.TestCase):
    def _bot_with_stale_buy(self):
        bot = entry.Bot()
        a = entry.Asset()
        a.pending = ("buy", 500, T)
        bot.assets["ETH"] = a
        bot.latest["ETH"] = 100
        bot.first_close["ETH"] = 100
        bot.step_t = T
        return bot, a

    def test_stale_buy_expires_and_frees_its_spend(self):
        bot, a = self._bot_with_stale_buy()
        self.assertEqual(bot.free_btc(), entry.START_PBTC - 500)
        # ETH never appears at its fill step (T + STEP) or the one after; SOL's line at
        # T + 2*STEP opens a step in which the mark is stale and must be dropped.
        bot.decide("SOL", T + 2 * STEP, 100, 100)
        self.assertIsNone(a.pending)
        self.assertEqual(bot.free_btc(), bot.btc)

    def test_pending_survives_into_its_own_fill_step(self):
        bot, a = self._bot_with_stale_buy()
        bot.decide("SOL", T + STEP, 100, 100)  # the fill step itself: not yet stale
        self.assertIsNotNone(a.pending)


if __name__ == "__main__":
    unittest.main()
