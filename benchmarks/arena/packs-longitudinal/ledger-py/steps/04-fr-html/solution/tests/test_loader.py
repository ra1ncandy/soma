import unittest

from ledgerkit import loader, rates, tax


DATA = {
    "number": "INV-2",
    "currency": "EUR",
    "issued_at": 1760000000,
    "lines": [{"description": "Widget", "quantity": 2, "unit_price": 1250, "tax_code": "DE-STD"}],
}


class LoaderTest(unittest.TestCase):
    def test_tax_code_becomes_rate(self):
        inv = loader.load_invoice(DATA)
        self.assertEqual(inv.lines[0].tax_code, "DE-STD")
        self.assertEqual(inv.lines[0].rate_bp, 1900)

    def test_missing_code_is_zero(self):
        data = dict(DATA, lines=[{"description": "Gift", "quantity": 1, "unit_price": 500}])
        line = loader.load_invoice(data).lines[0]
        self.assertEqual((line.tax_code, line.rate_bp), ("ZERO", 0))

    def test_unknown_code(self):
        bad = dict(DATA, lines=[dict(DATA["lines"][0], tax_code="XX-STD")])
        with self.assertRaises(tax.UnknownTaxCode):
            loader.load_invoice(bad)

    def test_zero_is_in_the_table(self):
        self.assertEqual(rates.RATES["ZERO"], 0)

    def test_french_codes(self):
        for code, bp in (("FR-STD", 2000), ("FR-RED", 550), ("FR-SUPER", 210)):
            self.assertEqual(rates.RATES[code], bp)
