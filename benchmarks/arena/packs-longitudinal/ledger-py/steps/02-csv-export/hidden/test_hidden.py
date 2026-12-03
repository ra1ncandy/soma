import json
import os
import subprocess
import sys
import tempfile
import unittest

from ledgerkit import config, export, totals
from ledgerkit.models import Invoice, Line

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADER = "number,description,quantity,unit_price,line_total\n"


def inv(currency, *lines, number="INV-7"):
    return Invoice(number, currency, 1760000000, list(lines))


class CsvTest(unittest.TestCase):
    def test_eur(self):
        i = inv("EUR", Line("Widget", 2, 1250, rate_bp=1900), Line("Gadget, large", 1, 10000))
        self.assertEqual(
            export.to_csv(i),
            HEADER + "INV-7,Widget,2,12.50,25.00\n" + 'INV-7,"Gadget, large",1,100.00,100.00\n',
        )

    def test_currency_exponent(self):
        self.assertEqual(export.to_csv(inv("JPY", Line("Ramen", 3, 1250))), HEADER + "INV-7,Ramen,3,1250,3750\n")
        self.assertEqual(export.to_csv(inv("KWD", Line("Oil", 2, 12345))), HEADER + "INV-7,Oil,2,12.345,24.690\n")

    def test_negative_and_small(self):
        i = inv("EUR", Line("Credit", 1, -500), Line("Cent", 1, -5), Line("Dime", 1, 7))
        self.assertEqual(
            export.to_csv(i),
            HEADER + "INV-7,Credit,1,-5.00,-5.00\nINV-7,Cent,1,-0.05,-0.05\nINV-7,Dime,1,0.07,0.07\n",
        )

    def test_quotes_are_doubled(self):
        i = inv("EUR", Line('5" pipe', 1, 100))
        self.assertEqual(export.to_csv(i), HEADER + 'INV-7,"5"" pipe",1,1.00,1.00\n')

    def test_empty_invoice(self):
        self.assertEqual(export.to_csv(inv("EUR")), HEADER)


class RegistrationTest(unittest.TestCase):
    def test_export_all_includes_csv_by_default(self):
        i = inv("EUR", Line("Widget", 2, 1250))
        out = export.export_all(i)
        self.assertEqual(sorted(out), ["csv", "json", "txt"])
        self.assertEqual(out["csv"], export.to_csv(i))
        self.assertEqual(json.loads(out["json"])["number"], "INV-7")

    def test_registered_everywhere(self):
        self.assertIn("csv", export.EXPORTERS)
        self.assertIn("csv", config.ENABLED_FORMATS)

    def test_explicit_format_list(self):
        self.assertEqual(list(export.export_all(inv("EUR"), ["csv"])), ["csv"])


class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", "-m", "ledgerkit", *args], cwd=ROOT, env=env,
                              capture_output=True, text=True)

    def test_export_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "inv.json")
            with open(src, "w") as f:
                json.dump({"number": "INV-9", "currency": "EUR", "issued_at": 1760000000,
                           "lines": [{"description": "Widget", "quantity": 2, "unit_price": 1250}]}, f)
            out = os.path.join(tmp, "out")
            r = self.run_cli("export", src, "--format", "csv", "--out", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sorted(os.listdir(out)), ["INV-9.csv"])
            with open(os.path.join(out, "INV-9.csv")) as f:
                self.assertEqual(f.read(), HEADER + "INV-9,Widget,2,12.50,25.00\n")
            out2 = os.path.join(tmp, "all")
            r = self.run_cli("export", src, "--out", out2)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sorted(os.listdir(out2)), ["INV-9.csv", "INV-9.json", "INV-9.txt"])


class StillTrueTest(unittest.TestCase):
    def test_tax_rounding(self):
        i = inv("EUR", *[Line("x", 1, 33, rate_bp=1900) for _ in range(3)])
        self.assertEqual(totals.tax_total(i), 19)

    def test_generated_rates_in_sync(self):
        self.assertTrue(refgen.rates_in_sync(ROOT))
