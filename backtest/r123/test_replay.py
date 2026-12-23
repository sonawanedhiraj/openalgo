"""Run with the repository root on PYTHONPATH."""

import unittest

import numpy as np
from early import select
from sensitivity import short_pick
from simulate import settle, signals, simulate


class ReplayTests(unittest.TestCase):
    def test_short_filter_never_substitutes(self):
        self.assertIsNone(short_pick([("against", 2, 1), ("volume", 3, -1)]))
        self.assertEqual(short_pick([("against", 0, -1)]), 0)

    def setUp(self):
        self.bars = np.tile([200.0, 200.0, 200.0, 200.0, 100000.0], (375, 1))

    def test_delayed_entry_and_cutoff(self):
        self.bars[75, 0] = 201.0
        self.bars[355, 0] = 200.5
        rows = simulate(self.bars, 75, 1)
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertEqual((r["entry"], r["fill"], r["minute"]), (200, 200.5, 355))
            self.assertLessEqual(r["qty"] * r["entry"] * 1.0015, 100000)

    def test_both_thresholds_and_gap(self):
        self.bars[78, 1:3] = [203, 197]
        for side in [1, -1]:
            for r in simulate(self.bars, 75, side):
                self.assertEqual(r["fill"], 200 - side)
        self.bars[78, 0] = 197
        self.assertEqual(simulate(self.bars, 75, 1)[0]["fill"], 197)

    def test_long_short_leg_order(self):
        for bp in [0, 2, 5, 10, 15]:
            self.assertEqual(settle(100, 105, 100, 1, bp), settle(105, 100, 100, -1, bp))
        net, fee = settle(133.94, 135.06, 273, 1, 10)
        self.assertAlmostEqual(fee, 39.05, places=2)
        self.assertAlmostEqual(net, 193.27, places=2)

    def test_ranking_and_missing_peer(self):
        block = np.tile(self.bars, (50, 1, 1))
        block[3, 74, 1:4] = [205, 200, 205]
        self.assertIn(("momentum", "both", 3, 1), signals(block[:, :75])[1])
        block[0, 2] = np.nan
        self.assertEqual(signals(block[:, :75]), (49, []))

    def test_early_does_not_see_later_bars(self):
        block = np.tile(self.bars, (50, 1, 1))
        block[1, 14, 1:4] = [205, 200, 205]
        previous = np.tile([200, 201, 199, 300000], (50, 1))
        n, picks = select(block, previous, 15)
        self.assertIn(("volume", 1, 1), picks)
        block[:, 15:] = np.nan
        self.assertEqual(select(block, previous, 15), (n, picks))


if __name__ == "__main__":
    unittest.main()
