import unittest

from ledgerly.money import format_cents, parse_amount


class MoneyTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_amount("19.99"), 1999)
        self.assertEqual(parse_amount("0.57"), 57)
        self.assertEqual(parse_amount("1,234.50"), 123450)
        self.assertEqual(parse_amount("-5.25"), -525)
        self.assertEqual(parse_amount("7"), 700)
        self.assertEqual(parse_amount("1.15"), 115)

    def test_format(self):
        self.assertEqual(format_cents(1999), "19.99")
        self.assertEqual(format_cents(5), "0.05")
        self.assertEqual(format_cents(-525), "-5.25")
        self.assertEqual(format_cents(123450), "1,234.50")


if __name__ == "__main__":
    unittest.main()
