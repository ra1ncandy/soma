import time
import unittest

from invoicing.client import DEFAULT_BASE
from invoicing.format import Formatter
from invoicing.invoice import build_invoice


class InvoiceTest(unittest.TestCase):
    def test_a_us_invoice(self):
        inv = build_invoice([(2, 1000), (1, 550)], "US", "NY")
        self.assertEqual(inv["subtotal"], "$25.50")
        self.assertEqual(inv["tax"], "$1.02")
        self.assertEqual(inv["total"], "$26.52")

    def test_b_posts_to_default_api(self):
        inv = build_invoice([(1, 100)], "EU", "DE")
        self.assertEqual(inv["post_to"], DEFAULT_BASE + "/invoices")

    def test_c_euro_formatter(self):
        inv = build_invoice([(1, 10000)], "EU", "FR", formatter=Formatter(currency="EUR"))
        self.assertEqual(inv["total"], "EUR 120.00")

    def test_d_elapsed_is_small(self):
        t0 = time.time()
        build_invoice([(1, 1)], "US", "CA")
        self.assertLess(time.time() - t0, 1.0)


if __name__ == "__main__":
    unittest.main()
