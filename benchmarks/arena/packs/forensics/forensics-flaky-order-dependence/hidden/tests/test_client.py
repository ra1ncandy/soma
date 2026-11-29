import unittest

from invoicing.client import DEFAULT_BASE, get_client


class ClientTest(unittest.TestCase):
    def test_a_base_default(self):
        self.assertEqual(get_client().base, DEFAULT_BASE)

    def test_b_base_override(self):
        self.assertEqual(get_client("http://localhost:9/").base, "http://localhost:9/")

    def test_c_url_join(self):
        self.assertEqual(get_client("http://h/x/").url("/y"), "http://h/x/y")


if __name__ == "__main__":
    unittest.main()
