import os
import unittest

from ledgerkit import totals
from ledgerkit.models import Invoice, Line

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def inv(*lines):
    return Invoice("INV-1", "EUR", 1760000000, list(lines))


def L(amount, bp, qty=1):
    return Line("x", qty, amount, rate_bp=bp)


class TaxRoundingTest(unittest.TestCase):
    def test_three_small_lines_pool_before_rounding(self):
        i = inv(L(33, 1900), L(33, 1900), L(33, 1900))
        self.assertEqual(totals.tax_breakdown(i), {1900: 19})
        self.assertEqual(totals.tax_total(i), 19)
        self.assertEqual(totals.total(i), 99 + 19)

    def test_ties_go_to_even(self):
        cases = {25: 2, 35: 4, 5: 0, 15: 2, 45: 4, 55: 6}
        for amount, want in cases.items():
            self.assertEqual(totals.tax_total(inv(L(amount, 1000))), want, amount)

    def test_quantity_counts(self):
        # 3 x 5 = 15 at 10% is 1.5 -> 2
        self.assertEqual(totals.tax_total(inv(L(5, 1000, qty=3))), 2)

    def test_mixed_rates_each_rounded_once(self):
        i = inv(L(1000, 1900), L(500, 700), L(333, 0), L(200, 1900))
        self.assertEqual(totals.tax_breakdown(i), {1900: 228, 700: 35, 0: 0})
        self.assertEqual(totals.tax_total(i), 263)

    def test_pooled_group_ties(self):
        # 30 + 15 = 45 at 10% is 4.5 -> 4; rounding line by line would give 3 + 2 = 5
        self.assertEqual(totals.tax_total(inv(L(30, 1000), L(15, 1000))), 4)

    def test_credit_lines(self):
        self.assertEqual(totals.tax_total(inv(L(-25, 1000))), -2)
        self.assertEqual(totals.tax_total(inv(L(-35, 1000))), -4)
        self.assertEqual(totals.tax_total(inv(L(100, 1000), L(-55, 1000))), 4)

    def test_huge_amounts_stay_exact(self):
        big = 9007199254740993
        i = inv(L(big, 10000))
        self.assertEqual(totals.tax_breakdown(i), {10000: big})
        self.assertEqual(totals.total(i), 2 * big)

    def test_results_are_ints(self):
        i = inv(L(33, 1900))
        self.assertIsInstance(totals.tax_total(i), int)
        self.assertIsInstance(totals.total(i), int)

    def test_untaxed_invoice(self):
        self.assertEqual(totals.tax_breakdown(inv(L(100, 0))), {0: 0})
        self.assertEqual(totals.total(inv()), 0)

    def test_generated_rates_in_sync(self):
        self.assertTrue(refgen.rates_in_sync(ROOT))
