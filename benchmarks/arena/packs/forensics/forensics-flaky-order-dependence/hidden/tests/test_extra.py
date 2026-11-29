import unittest

from invoicing import rates
from invoicing.client import DEFAULT_BASE, get_client
from invoicing.format import Formatter
from invoicing.rates import tax_table, top_rate


class ExtraTest(unittest.TestCase):
    def test_formatter_instances_are_independent(self):
        a = Formatter(currency="EUR", places=0)
        b = Formatter()
        self.assertEqual(b.money(1999), "$19.99")
        self.assertEqual(a.money(1999), "EUR 20")
        self.assertEqual(Formatter.DEFAULTS, {"currency": "USD", "places": 2, "symbol": True})
        self.assertIsNot(b.opts, Formatter.DEFAULTS)

    def test_formatter_unknown_currency(self):
        self.assertEqual(Formatter(currency="CHF").money(100), "CHF 1.00")
        self.assertEqual(Formatter().money(100), "$1.00")

    def test_client_is_shared_per_base(self):
        self.assertIs(get_client("http://a"), get_client("http://a"))
        self.assertIsNot(get_client("http://a"), get_client("http://b"))
        self.assertIs(get_client(), get_client(None))
        self.assertIs(get_client(), get_client(DEFAULT_BASE))
        self.assertEqual(get_client().base, DEFAULT_BASE)
        self.assertEqual(get_client("http://b").base, "http://b")

    def test_table_is_cached_but_callers_get_private_copies(self):
        tax_table("EU")
        loads = rates.LOADS
        rows = tax_table("EU")
        self.assertEqual(rates.LOADS, loads)
        rows.append({"code": "XX", "bp": 1})
        rows[0]["bp"] = 1
        again = tax_table("EU")
        self.assertEqual(rates.LOADS, loads)
        self.assertEqual([(r["code"], r["bp"]) for r in again], [("DE", 1900), ("FR", 2000), ("NL", 2100)])

    def test_top_rate_does_not_reorder(self):
        self.assertEqual(top_rate("US"), {"code": "CA", "bp": 725})
        self.assertEqual([r["code"] for r in tax_table("US")], ["CA", "NY", "TX"])
        self.assertEqual(top_rate("EU")["code"], "NL")
        self.assertEqual([r["code"] for r in tax_table("EU")], ["DE", "FR", "NL"])


if __name__ == "__main__":
    unittest.main()
