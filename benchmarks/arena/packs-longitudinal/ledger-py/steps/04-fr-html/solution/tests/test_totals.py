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
        inv = invoice(Line("Widget", 2, 1250, tax_code="DE-STD"))
        self.assertEqual(totals.tax_breakdown(inv), {1900: 475})
        self.assertEqual(totals.tax_total(inv), 475)
        self.assertEqual(totals.total(inv), 2975)

    def test_untaxed_line(self):
        inv = invoice(Line("Gift", 1, 1000))
        self.assertEqual(totals.tax_total(inv), 0)

    def test_tax_is_rounded_once_per_rate(self):
        # 3 x 0.33 at 19%: 18.81 cents in total, not 3 x 6.27 truncated
        inv = invoice(*[Line("Item", 1, 33, tax_code="DE-STD") for _ in range(3)])
        self.assertEqual(totals.tax_breakdown(inv), {1900: 19})

    def test_ties_round_half_even(self):
        # 1.50 at 19% is 28.5 cents -> 28
        self.assertEqual(totals.tax_total(invoice(Line("a", 1, 150, tax_code="DE-STD"))), 28)
        # 0.50 at 7% is 3.5 cents -> 4
        self.assertEqual(totals.tax_total(invoice(Line("a", 1, 50, tax_code="DE-RED"))), 4)

    def test_codes_with_one_rate_are_pooled(self):
        inv = invoice(Line("a", 1, 33, tax_code="DE-STD"), Line("b", 1, 33, tax_code="RO-STD"),
                      Line("c", 1, 33, tax_code="DE-STD"))
        self.assertEqual(totals.tax_breakdown(inv), {1900: 19})
