import unittest

from ledgerkit import loader, tax


DATA = {
    "number": "INV-2",
    "currency": "EUR",
    "issued_at": 1760000000,
    "lines": [{"description": "Widget", "quantity": 2, "unit_price": 1250, "tax_code": "DE-STD"}],
}


class LoaderTest(unittest.TestCase):
    def test_tax_code_becomes_rate(self):
        inv = loader.load_invoice(DATA)
        self.assertEqual(inv.lines[0].rate_bp, 1900)

    def test_unknown_code(self):
        bad = dict(DATA, lines=[dict(DATA["lines"][0], tax_code="XX-STD")])
        with self.assertRaises(tax.UnknownTaxCode):
            loader.load_invoice(bad)
