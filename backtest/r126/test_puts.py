import unittest

import numpy as np
from replay import cash, sell_at


class PutStudy(unittest.TestCase):
    def test_no_same_bar_fill(self):
        self.assertEqual(
            sell_at(
                np.array([16, 17]),
                np.array([122.0, 123.0]),
                np.array([80.0, 93.0]),
                100,
                "S10T20",
                30,
            ),
            17,
        )

    def test_stop(self):
        self.assertEqual(
            sell_at(
                np.array([16, 20]),
                np.array([101.0, 105.0]),
                np.array([99.0, 85.0]),
                100,
                "S10T40",
                60,
            ),
            21,
        )

    def test_stock_close_or_deadline(self):
        for t, expected in [(20, 21), (355, 355)]:
            self.assertEqual(sell_at(None, None, None, 0, "stock", t), expected)

    def test_horizon(self):
        self.assertEqual(sell_at([18], None, None, 0, "30m", 30), 48)

    def test_fees(self):
        net, fee = cash(10000, 11000, 0)
        self.assertAlmostEqual(fee, (40 + 21000 * 0.000356301) * 1.18 + 16.5 + 0.30)
        self.assertAlmostEqual(net, 1000 - fee)
        self.assertAlmostEqual(sum(cash(10000, 11000, 1.47)), 1000 - 21000 * 0.00735)


if __name__ == "__main__":
    unittest.main()
