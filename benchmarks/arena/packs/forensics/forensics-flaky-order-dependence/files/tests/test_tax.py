import unittest

from invoicing.rates import tax_table, top_rate


class TaxTest(unittest.TestCase):
    def test_a_table_order(self):
        self.assertEqual([r["code"] for r in tax_table("US")], ["CA", "NY", "TX"])

    def test_b_top_rate(self):
        self.assertEqual(top_rate("US")["code"], "CA")
        self.assertEqual(top_rate("EU")["code"], "NL")

    def test_c_eu_first_row(self):
        self.assertEqual(tax_table("EU")[0]["code"], "DE")


if __name__ == "__main__":
    unittest.main()
