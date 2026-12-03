import json
import unittest

from ledgerkit import export
from ledgerkit.models import Invoice, Line

INV = Invoice("INV-1", "EUR", 1760000000, [Line("Widget", 2, 1250, rate_bp=1900)])


class ExportTest(unittest.TestCase):
    def test_json(self):
        data = json.loads(export.to_json(INV))
        self.assertEqual(data["number"], "INV-1")
        self.assertEqual(data["total"], 2975)
        self.assertEqual(data["tax"], {"1900": 475})

    def test_txt(self):
        text = export.to_txt(INV)
        self.assertIn("Total: 29.75 EUR", text)
        self.assertIn("Tax 19%: 4.75 EUR", text)

    def test_export_all_default(self):
        self.assertEqual(sorted(export.export_all(INV)), ["json", "txt"])
