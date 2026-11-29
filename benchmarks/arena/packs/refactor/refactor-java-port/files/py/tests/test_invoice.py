import unittest
from decimal import Decimal

from invoice.allocate import allocate
from invoice.money import format_money, plain
from invoice.parser import parse
from invoice.render import render_all


class InvoiceTest(unittest.TestCase):
    def test_money(self):
        self.assertEqual(format_money(Decimal("-1234.565"), "EUR"), "-€1,234.56")
        self.assertEqual(format_money(Decimal("1234.5"), "JPY"), "¥1,234")
        self.assertEqual(plain(Decimal("100")), "100")

    def test_allocate(self):
        self.assertEqual(allocate(100, [1, 1, 1]), [34, 33, 33])
        self.assertEqual(allocate(-100, [1, 1, 1]), [-33, -33, -34])
        self.assertEqual(sum(allocate(-10001, [1, 1, 1])), -10001)

    def test_render(self):
        text = render_all(parse("customer: A\ncurrency: USD\ndate: 2024-03-01\nline: x | 2 | 1.005\n"))
        self.assertIn("Total: $2.01", text)
        self.assertIn("Due: 2024-04-01 (Mon) - net 30", text)


if __name__ == "__main__":
    unittest.main()
