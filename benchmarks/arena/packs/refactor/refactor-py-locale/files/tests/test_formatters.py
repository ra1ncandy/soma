import unittest

from reportkit import formatters, format_value
from reportkit.plugins import units


class FormatterTest(unittest.TestCase):
    def test_int(self):
        self.assertEqual(formatters.fmt_int(1234567), "1,234,567")
        self.assertEqual(formatters.fmt_int(-12), "-12")

    def test_money(self):
        self.assertEqual(formatters.fmt_money(123450), "$1,234.50")
        self.assertEqual(formatters.fmt_money(-5), "-$0.05")

    def test_percent(self):
        self.assertEqual(format_value(0.125, "percent"), "12.5%")
        self.assertEqual(format_value(0.5, "percent"), "50%")

    def test_date(self):
        self.assertEqual(format_value("2024-03-05", "date"), "Mar 05, 2024")

    def test_units(self):
        self.assertEqual(units.fmt_bytes(1536), "1.5 KB")
        self.assertEqual(units.fmt_duration(3900), "1h 05m")


if __name__ == "__main__":
    unittest.main()
