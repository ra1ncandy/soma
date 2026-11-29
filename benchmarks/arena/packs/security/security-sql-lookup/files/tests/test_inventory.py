import sqlite3
import unittest

from inventory import find_items, get_item, init_db, record_sale, sales_for


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        init_db(self.conn)
        self.conn.executemany(
            "INSERT INTO items VALUES (?,?,?,?,?)",
            [("A1", "Anvil", "tools", 5000, 3), ("B2", "Bolt", "hardware", 25, 900)],
        )
        self.conn.commit()

    def test_find(self):
        self.assertEqual([i["sku"] for i in find_items(self.conn, name_contains="an")], ["A1"])
        self.assertEqual([i["sku"] for i in find_items(self.conn, order_by="price_cents")], ["B2", "A1"])

    def test_sale(self):
        record_sale(self.conn, "A1", 1, "first")
        self.assertEqual(get_item(self.conn, "A1")["stock"], 2)
        self.assertEqual(sales_for(self.conn, "A1"), [(1, "first")])


if __name__ == "__main__":
    unittest.main()
