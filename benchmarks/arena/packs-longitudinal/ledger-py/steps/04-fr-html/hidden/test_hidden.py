import json
import os
import subprocess
import sys
import tempfile
import unittest

from ledgerkit import config, export, rates, tax, totals
from ledgerkit.models import Invoice, Line

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def inv(currency, *lines, number="INV-12"):
    return Invoice(number, currency, 1760000000, list(lines))


class FrenchRatesTest(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(rates.RATES["FR-STD"], 2000)
        self.assertEqual(rates.RATES["FR-RED"], 550)
        self.assertEqual(rates.RATES["FR-SUPER"], 210)
        self.assertEqual(tax.lookup("FR-RED"), 550)

    def test_old_codes_kept(self):
        for code, bp in (("DE-STD", 1900), ("DE-RED", 700), ("GB-STD", 2000), ("RO-STD", 1900), ("RO-RED", 900), ("ZERO", 0)):
            self.assertEqual(rates.RATES[code], bp)

    def test_generated_file_is_in_sync_with_the_csv(self):
        self.assertTrue(refgen.rates_in_sync(ROOT))

    def test_lines_use_the_codes(self):
        self.assertEqual(Line("w", 1, 100, tax_code="FR-SUPER").rate_bp, 210)
        i = inv("EUR", Line("a", 1, 1000, tax_code="FR-STD"), Line("b", 1, 1000, tax_code="FR-RED"),
                Line("c", 1, 1000, tax_code="FR-SUPER"))
        self.assertEqual(totals.tax_breakdown(i), {2000: 200, 550: 55, 210: 21})


class HtmlTest(unittest.TestCase):
    def test_document(self):
        i = inv("EUR", Line("Widget", 2, 1250, tax_code="FR-STD"), Line("Gift", 1, 500))
        text = export.to_html(i)
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertIn("<title>Invoice INV-12</title>", text)
        self.assertIn("<h1>Invoice INV-12</h1>", text)
        self.assertIn('<table class="lines">', text)
        self.assertIn('<table class="totals">', text)
        self.assertIn("<tr><td>Widget</td><td>2</td><td>12.50</td><td>FR-STD</td><td>25.00</td></tr>", text)
        self.assertIn("<tr><td>Gift</td><td>1</td><td>5.00</td><td>ZERO</td><td>5.00</td></tr>", text)
        self.assertIn("<tr><th>Subtotal</th><td>30.00</td></tr>", text)
        self.assertIn("<tr><th>Tax 20%</th><td>5.00</td></tr>", text)
        self.assertIn("<tr><th>Total</th><td>35.00</td></tr>", text)
        self.assertEqual(text.count("<th>Tax "), 1)  # the zero rate gets no row
        self.assertLess(text.index("Widget"), text.index("<th>Subtotal</th>"))

    def test_fractional_rate_label_and_rounding(self):
        i = inv("EUR", Line("a", 1, 1000, tax_code="FR-RED"), Line("b", 1, 100, tax_code="FR-SUPER"))
        text = export.to_html(i)
        self.assertIn("<th>Tax 5.5%</th><td>0.55</td>", text)
        self.assertIn("<th>Tax 2.1%</th><td>0.02</td>", text)
        self.assertLess(text.index("Tax 2.1%"), text.index("Tax 5.5%"))

    def test_description_is_escaped(self):
        i = inv("EUR", Line("Tom & Jerry <b>", 1, 100))
        text = export.to_html(i)
        self.assertIn("<td>Tom &amp; Jerry &lt;b&gt;</td>", text)
        self.assertNotIn("<b>", text)

    def test_currency_exponent(self):
        i = inv("JPY", Line("Ramen", 3, 1250, tax_code="FR-STD"))
        text = export.to_html(i)
        self.assertIn("<td>1250</td><td>FR-STD</td><td>3750</td>", text)
        self.assertIn("<tr><th>Tax 20%</th><td>750</td></tr>", text)
        self.assertIn("<tr><th>Total</th><td>4500</td></tr>", text)

    def test_negative_amounts(self):
        i = inv("EUR", Line("Credit", 1, -5, tax_code="ZERO"))
        self.assertIn("<td>-0.05</td><td>ZERO</td><td>-0.05</td>", export.to_html(i))


class RegistrationTest(unittest.TestCase):
    def test_export_all_and_config(self):
        i = inv("EUR", Line("Widget", 2, 1250, tax_code="FR-STD"))
        out = export.export_all(i)
        self.assertEqual(sorted(out), ["csv", "html", "json", "txt"])
        self.assertEqual(out["html"], export.to_html(i))
        self.assertIn("html", export.EXPORTERS)
        self.assertIn("html", config.ENABLED_FORMATS)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "inv.json")
            with open(src, "w") as f:
                json.dump({"number": "INV-9", "currency": "EUR", "issued_at": 1760000000,
                           "lines": [{"description": "Widget", "quantity": 2, "unit_price": 1250, "tax_code": "FR-STD"}]}, f)
            env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"), PYTHONDONTWRITEBYTECODE="1")
            out = os.path.join(tmp, "out")
            r = subprocess.run([sys.executable, "-B", "-m", "ledgerkit", "export", src, "--format", "html", "--out", out],
                               cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(out, "INV-9.html")) as f:
                self.assertIn("<tr><th>Tax 20%</th><td>5.00</td></tr>", f.read())
            r = subprocess.run([sys.executable, "-B", "-m", "ledgerkit", "rates"], cwd=ROOT, env=env,
                               capture_output=True, text=True)
            self.assertIn("FR-SUPER", r.stdout)
