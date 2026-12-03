import json
import unittest

from ledgerkit import export
from ledgerkit.models import Invoice, Line

INV = Invoice("INV-1", "EUR", 1760000000, [Line("Widget", 2, 1250, tax_code="DE-STD")])


class ExportTest(unittest.TestCase):
    def test_json(self):
        data = json.loads(export.to_json(INV))
        self.assertEqual(data["number"], "INV-1")
        self.assertEqual(data["total"], 2975)
        self.assertEqual(data["tax"], {"1900": 475})
        self.assertEqual(data["lines"][0]["tax_code"], "DE-STD")
        self.assertNotIn("rate_bp", data["lines"][0])

    def test_txt(self):
        text = export.to_txt(INV)
        self.assertIn("Total: 29.75 EUR", text)
        self.assertIn("Tax 19%: 4.75 EUR", text)

    def test_csv(self):
        inv = Invoice("INV-3", "JPY", 1760000000, [Line("Ramen, large", 3, 1250)])
        self.assertEqual(
            export.to_csv(inv),
            'number,description,quantity,unit_price,line_total\nINV-3,"Ramen, large",3,1250,3750\n',
        )

    def test_html(self):
        inv = Invoice("INV-4", "EUR", 1760000000, [Line("Tom & Jerry", 2, 1250, tax_code="FR-STD")])
        text = export.to_html(inv)
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertIn("<tr><td>Tom &amp; Jerry</td><td>2</td><td>12.50</td><td>FR-STD</td><td>25.00</td></tr>", text)
        self.assertIn("<tr><th>Tax 20%</th><td>5.00</td></tr>", text)

    def test_export_all_default(self):
        self.assertEqual(sorted(export.export_all(INV)), ["csv", "html", "json", "txt"])
