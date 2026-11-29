import unittest
from datetime import date, datetime

from bizcal import add_business_days, business_days_between, is_business_day

XMAS = [date(2024, 12, 25), date(2024, 12, 26)]


class CalendarTest(unittest.TestCase):
    def test_is_business_day(self):
        self.assertTrue(is_business_day(date(2024, 3, 4)))
        self.assertFalse(is_business_day(date(2024, 3, 2)))
        self.assertFalse(is_business_day(date(2024, 12, 25), XMAS))

    def test_add_forward(self):
        self.assertEqual(add_business_days(date(2024, 3, 1), 1), date(2024, 3, 4))
        self.assertEqual(add_business_days(date(2024, 12, 24), 1, XMAS), date(2024, 12, 27))

    def test_add_backward_skips_holidays(self):
        self.assertEqual(add_business_days(date(2024, 1, 2), -1, [date(2024, 1, 1)]), date(2023, 12, 29))

    def test_add_zero_rolls_forward(self):
        self.assertEqual(add_business_days(date(2024, 3, 2), 0), date(2024, 3, 4))
        self.assertEqual(add_business_days(date(2024, 3, 5), 0), date(2024, 3, 5))

    def test_datetime_holidays(self):
        self.assertEqual(add_business_days(date(2024, 12, 24), 1, [datetime(2024, 12, 25, 0, 0)]), date(2024, 12, 26))

    def test_between(self):
        self.assertEqual(business_days_between(date(2024, 3, 2), date(2024, 3, 8)), 5)
        self.assertEqual(business_days_between(date(2024, 3, 8), date(2024, 3, 2)), -5)

    def test_types(self):
        with self.assertRaises(TypeError):
            add_business_days("2024-03-01", 1)
        with self.assertRaises(TypeError):
            add_business_days(date(2024, 3, 1), 1.0)


if __name__ == "__main__":
    unittest.main()
