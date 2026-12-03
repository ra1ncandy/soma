import unittest

from ledgerkit import money


class MoneyTest(unittest.TestCase):
    def test_round_div_ties_go_to_even(self):
        self.assertEqual(money.round_div(5, 2), 2)
        self.assertEqual(money.round_div(7, 2), 4)
        self.assertEqual(money.round_div(-5, 2), -2)

    def test_round_div_not_a_tie(self):
        self.assertEqual(money.round_div(26, 10), 3)
        self.assertEqual(money.round_div(24, 10), 2)

    def test_format_minor(self):
        self.assertEqual(money.format_minor(1250, "EUR"), "12.50")
        self.assertEqual(money.format_minor(-5, "EUR"), "-0.05")
        self.assertEqual(money.format_minor(1250, "JPY"), "1250")

    def test_format_bp(self):
        self.assertEqual(money.format_bp(1900), "19%")
        self.assertEqual(money.format_bp(550), "5.5%")
