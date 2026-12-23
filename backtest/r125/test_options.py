import unittest

import pandas as pd
from replay import fund, price


class Checks(unittest.TestCase):
    def setUp(self):
        self.x = pd.DataFrame(
            {
                "id": [1, 2, 3],
                "a": [15.0, 15.0, 15.0],
                "b": [16.0, 16.0, 16.0],
                "lot": [1000] * 3,
                "buy_time": [1, 2, 4],
                "sell_time": [3, 4, 6],
            }
        )

    def test_overlap(self):
        self.assertEqual(fund(price(self.x, 0.0147)).id.tolist(), [1, 3])

    def test_lot_too_large(self):
        self.x["lot"] = 2000
        self.assertTrue(fund(price(self.x, 0)).empty)

    def test_cash_loss(self):
        self.x["b"] = 2
        self.assertEqual(len(fund(price(self.x, 0))), 1)

    def test_costs(self):
        y = price(self.x, 0.0147)
        self.assertAlmostEqual(y.friction.iloc[0], 227.85)
        self.assertAlmostEqual(y.option_gross.iloc[0], 1000)
        self.assertLess(y.net.iloc[0], price(self.x, 0).net.iloc[0])

    def test_no_same_minute_reuse(self):
        self.x.loc[2, "buy_time"] = 3
        self.assertEqual(len(fund(price(self.x, 0))), 1)


if __name__ == "__main__":
    unittest.main()
