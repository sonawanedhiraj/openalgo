import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd
from replay import costs, metrics, trades


class TestExecution(unittest.TestCase):
    def paths(self):
        r = SimpleNamespace(
            date=pd.Timestamp("2025-05-02"),
            expiry=pd.Timestamp("2025-05-29"),
            cover_min=15,
            lot=100,
            level=1,
        )
        return {
            (0, "ITM1"): (
                r,
                101,
                20,
                10,
                np.array([6, 7, 8, 9, 37, 38]),
                np.array([19, 20, 19, 21, 12, 20]),
                np.array([11, 11, 15, 12, 11, 11]),
                np.array([9, 8, 6, 10, 8, 7]),
                np.array([10, 10, 10, 11, 9, 8]),
            )
        }

    def test_cap_and_next_minute(self):
        q = trades(self.paths(), 75, 0.05).query("mode=='one'").set_index("exit_rule")
        self.assertEqual(q.loc["30m", "minute"], 7)
        self.assertEqual(q.loc["30m", "delay"], 1)
        self.assertEqual(q.loc["S10T20", "start"], 9)
        self.assertEqual(q.loc["S10T20", "delay"], 0)
        self.assertAlmostEqual(q.loc["30m", "net"], 794 - 1007.5 - costs(1007.5, 794))

    def test_no_exit(self):
        q = trades(self.paths(), 75, 0.05).query("exit_rule=='1430'")
        self.assertTrue((q.delay == -1).all())
        self.assertTrue((q.net < -q.paid).all())

    def test_insufficient_volume(self):
        self.assertTrue(trades(self.paths(), 75, 0.025).empty)

    def test_calendar(self):
        t = pd.DataFrame({"date": pd.to_datetime([f"{y}-01-01" for y in range(2021, 2027)])})
        r = metrics(t, np.array([-50000, 200000, 200000, 200000, 200000, -100000]))
        self.assertEqual(r["floor"], -10)
        self.assertAlmostEqual(r["dd"], 20)


if __name__ == "__main__":
    unittest.main()
