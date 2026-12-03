import unittest

from ledgerkit import totals
from ledgerkit.models import Invoice, Line


def invoice(*lines):
    return Invoice("INV-1", "EUR", 1760000000, list(lines))


class TotalsTest(unittest.TestCase):
    def test_subtotal(self):
        inv = invoice(Line("Widget", 2, 1250), Line("Gadget", 1, 500))
        self.assertEqual(totals.subtotal(inv), 3000)

    def test_single_line_tax(self):
        inv = invoice(Line("Widget", 2, 1250, rate_bp=1900))
        self.assertEqual(totals.tax_breakdown(inv), {1900: 475})
        self.assertEqual(totals.tax_total(inv), 475)
        self.assertEqual(totals.total(inv), 2975)

    def test_untaxed_line(self):
        inv = invoice(Line("Gift", 1, 1000))
        self.assertEqual(totals.tax_total(inv), 0)

    def test_tax_is_rounded_once_per_rate(self):
        # 3 x 0.33 at 19%: 18.81 cents in total, not 3 x 6.27 truncated
        inv = invoice(*[Line("Item", 1, 33, rate_bp=1900) for _ in range(3)])
        self.assertEqual(totals.tax_breakdown(inv), {1900: 19})

    def test_ties_round_half_even(self):
        self.assertEqual(totals.tax_total(invoice(Line("a", 1, 25, rate_bp=1000))), 2)
        self.assertEqual(totals.tax_total(invoice(Line("a", 1, 35, rate_bp=1000))), 4)
