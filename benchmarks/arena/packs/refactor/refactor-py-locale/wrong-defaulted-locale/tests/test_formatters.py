import unittest

from reportkit import formatters, format_value
from reportkit.locales import DE, EN
from reportkit.plugins import units


class FormatterTest(unittest.TestCase):
    def test_int(self):
        self.assertEqual(formatters.fmt_int(1234567, EN), "1,234,567")
        self.assertEqual(formatters.fmt_int(-12, EN), "-12")

    def test_money(self):
        self.assertEqual(formatters.fmt_money(123450, EN), "$1,234.50")
        self.assertEqual(formatters.fmt_money(-5, EN), "-$0.05")
        self.assertEqual(formatters.fmt_money(-123450, DE), "-1.234,50 €")

    def test_percent(self):
        self.assertEqual(format_value(0.125, "percent", EN), "12.5%")
        self.assertEqual(format_value(0.5, "percent", EN), "50%")

    def test_date(self):
        self.assertEqual(format_value("2024-03-05", "date", EN), "Mar 05, 2024")

    def test_units(self):
        self.assertEqual(units.fmt_bytes(1536, EN), "1.5 KB")
        self.assertEqual(units.fmt_bytes(1536, DE), "1,5 KB")
        self.assertEqual(units.fmt_duration(3900, EN), "1h 05m")


if __name__ == "__main__":
    unittest.main()
