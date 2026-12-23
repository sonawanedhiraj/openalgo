"""Small deterministic portfolio checks."""

import unittest
from types import SimpleNamespace

from portfolio import run, settle, size, specs


def signal(symbol, finish=355, price=100, exit_price=101, gate=True):
    return SimpleNamespace(
        symbol=symbol, valid=True, gate=gate, price=price, risk=1, t355=finish, p355=exit_price
    )


class PortfolioTest(unittest.TestCase):
    def test_reuse(self):
        blocks = [
            (15, [signal("A", 31)]),
            (30, [signal("B", 40)]),
            (45, [signal("A"), signal("C")]),
        ]
        df = run([("2024-01-01", blocks)], ("short", 3, 1, 355, "equal"), 5, True)
        self.assertEqual(list(df.symbol), ["A", "C"])

    def test_exposure(self):
        orders = []
        for _ in range(6):
            q, v, r, c = size(100, 1, 6, "equal", 20000, orders)
            self.assertGreater(q, 0)
            orders.append((355, v, r, c, 0))
        self.assertLessEqual(sum(x[1] / 5 + x[3] for x in orders), 20000)
        self.assertLessEqual(sum(x[2] for x in orders), 500)

    def test_downsize(self):
        self.assertLess(
            size(500, 1, 1, "equal", 9000, [])[0], size(500, 1, 1, "equal", 20000, [])[0]
        )
        self.assertEqual(size(500, 1, 1, "equal", -5, [])[0], 0)

    def test_winner_gate(self):
        scans = [("2024-01-01", [(15, [signal("X", gate=False)]), (30, [signal("Y")])])]
        self.assertTrue(run(scans, next(specs()), 5, True).empty)

    def test_costs(self):
        self.assertAlmostEqual(settle(1138.95, 1137.20, 47, -1, 10)[0], -81.58, places=2)

    def test_count_and_pnl(self):
        scans = [("2025-01-01", [(15, [signal("A"), signal("B"), signal("C")])])]
        r = run(scans, ("open_gate", 2, 2, 355, "equal"), 5)
        self.assertEqual(r[:3], [2, 1, 2])
        self.assertLess(r[6], 0)


if __name__ == "__main__":
    unittest.main()
