import unittest

from invoicing.format import Formatter


class FormatTest(unittest.TestCase):
    def test_a_default_usd(self):
        self.assertEqual(Formatter().money(1999), "$19.99")

    def test_b_euro(self):
        self.assertEqual(Formatter(currency="EUR").money(1999), "EUR 19.99")

    def test_c_no_symbol(self):
        self.assertEqual(Formatter(symbol=False).money(5), "0.05")

    def test_d_places_zero(self):
        self.assertEqual(Formatter(places=0).money(1999), "$20")


if __name__ == "__main__":
    unittest.main()
