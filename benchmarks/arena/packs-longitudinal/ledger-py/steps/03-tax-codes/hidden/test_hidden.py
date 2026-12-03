import json
import os
import unittest

from ledgerkit import export, rates, tax, totals
from ledgerkit.models import Invoice, Line
from ledgerkit import loader

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def inv(*lines):
    return Invoice("INV-5", "EUR", 1760000000, list(lines))


class LineTest(unittest.TestCase):
    def test_rate_comes_from_the_code(self):
        self.assertEqual(Line("w", 1, 100, tax_code="DE-STD").rate_bp, 1900)
        self.assertEqual(Line("w", 1, 100, tax_code="DE-RED").rate_bp, 700)
        self.assertEqual(Line("w", 1, 100, "RO-RED").rate_bp, 900)

    def test_default_code_is_zero(self):
        line = Line("w", 1, 100)
        self.assertEqual(line.tax_code, "ZERO")
        self.assertEqual(line.rate_bp, 0)

    def test_unknown_code_fails_at_creation(self):
        with self.assertRaises(tax.UnknownTaxCode):
            Line("w", 1, 100, tax_code="XX-STD")
        self.assertTrue(issubclass(tax.UnknownTaxCode, ValueError))

    def test_amount(self):
        self.assertEqual(Line("w", 3, 250, tax_code="GB-STD").amount, 750)


class RatesTest(unittest.TestCase):
    def test_zero_code(self):
        self.assertEqual(rates.RATES["ZERO"], 0)
        self.assertEqual(tax.lookup("ZERO"), 0)

    def test_existing_codes_unchanged(self):
        self.assertEqual(rates.RATES["DE-STD"], 1900)
        self.assertEqual(rates.RATES["GB-STD"], 2000)
        self.assertEqual(rates.RATES["RO-RED"], 900)

    def test_generated_file_is_in_sync_with_the_csv(self):
        self.assertTrue(refgen.rates_in_sync(ROOT))
        with open(os.path.join(ROOT, "data", "tax_rates.csv")) as f:
            self.assertIn("ZERO,0", f.read())


class LoaderTest(unittest.TestCase):
    def test_codes_pass_through(self):
        data = {"number": "INV-5", "currency": "EUR", "issued_at": 1760000000,
                "lines": [{"description": "a", "quantity": 1, "unit_price": 100, "tax_code": "DE-RED"},
                          {"description": "b", "quantity": 2, "unit_price": 50}]}
        i = loader.load_invoice(data)
        self.assertEqual([l.tax_code for l in i.lines], ["DE-RED", "ZERO"])
        self.assertEqual([l.rate_bp for l in i.lines], [700, 0])

    def test_unknown_code(self):
        data = {"number": "INV-5", "currency": "EUR", "issued_at": 1760000000,
                "lines": [{"description": "a", "quantity": 1, "unit_price": 100, "tax_code": "FR-STD"}]}
        with self.assertRaises(tax.UnknownTaxCode):
            loader.load_invoice(data)


class TotalsTest(unittest.TestCase):
    def test_breakdown_keyed_by_rate(self):
        i = inv(Line("a", 1, 1000, tax_code="DE-STD"), Line("b", 1, 500, tax_code="DE-RED"), Line("c", 1, 300))
        self.assertEqual(totals.tax_breakdown(i), {1900: 190, 700: 35, 0: 0})
        self.assertEqual(totals.total(i), 1800 + 225)

    def test_codes_with_the_same_rate_are_pooled(self):
        i = inv(Line("a", 1, 33, tax_code="DE-STD"), Line("b", 1, 33, tax_code="RO-STD"),
                Line("c", 1, 33, tax_code="DE-STD"))
        self.assertEqual(totals.tax_breakdown(i), {1900: 19})

    def test_ties(self):
        self.assertEqual(totals.tax_total(inv(Line("a", 1, 150, tax_code="DE-STD"))), 28)
        self.assertEqual(totals.tax_total(inv(Line("a", 1, 50, tax_code="DE-RED"))), 4)


class ExportTest(unittest.TestCase):
    def test_json_lines_carry_the_code(self):
        i = inv(Line("a", 2, 1250, tax_code="DE-STD"), Line("b", 1, 100))
        data = json.loads(export.to_json(i))
        self.assertEqual([l["tax_code"] for l in data["lines"]], ["DE-STD", "ZERO"])
        for l in data["lines"]:
            self.assertNotIn("rate_bp", l)
        self.assertEqual(data["lines"][0]["amount"], 2500)
        self.assertEqual(data["tax"], {"0": 0, "1900": 475})
        self.assertEqual(data["total"], 2600 + 475)

    def test_other_formats_still_work(self):
        i = inv(Line("a", 2, 1250, tax_code="DE-STD"))
        out = export.export_all(i)
        self.assertEqual(sorted(out), ["csv", "json", "txt"])
        self.assertIn("Tax 19%: 4.75 EUR", out["txt"])
