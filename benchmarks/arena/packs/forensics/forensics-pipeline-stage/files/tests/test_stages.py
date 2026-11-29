import unittest

from pipeline.aggregate import aggregate
from pipeline.dedupe import dedupe
from pipeline.enrich import enrich
from pipeline.normalize import normalize
from pipeline.parse import parse


class StageTests(unittest.TestCase):
    def test_parse(self):
        lines = ["account,txn_id,rev,ts,amount,currency\n", "acme,t1,,2024-01-01,10.50,usd\n", "\n", "bad,row\n"]
        self.assertEqual(parse(lines), [{"account": "acme", "txn_id": "t1", "rev": 0, "ts": "2024-01-01", "amount": "10.50", "currency": "usd"}])

    def test_normalize(self):
        r = {"account": "acme", "txn_id": "t", "rev": 1, "ts": "x", "amount": "1,234.505", "currency": "eur"}
        out = normalize([r])[0]
        self.assertEqual((out["account"], out["amount_cents"], out["currency"]), ("ACME", 123451, "EUR"))

    def test_dedupe_drops_exact_duplicates(self):
        r = {"account": "A", "txn_id": "1", "rev": 0}
        s = {"account": "A", "txn_id": "2", "rev": 0}
        self.assertEqual(dedupe([r, s, dict(r)]), [r, s])

    def test_enrich(self):
        recs = [{"account": "A", "amount_cents": 1000, "currency": "EUR"}, {"account": "A", "amount_cents": 5, "currency": "XXX"}]
        out = enrich(recs, {"EUR": "1.0845"})
        self.assertEqual([r["usd_cents"] for r in out], [1085])

    def test_aggregate(self):
        recs = [{"account": "B", "usd_cents": 5}, {"account": "A", "usd_cents": 7}, {"account": "B", "usd_cents": -2}]
        self.assertEqual(aggregate(recs), {"A": {"txns": 1, "usd_cents": 7}, "B": {"txns": 2, "usd_cents": 3}})


if __name__ == "__main__":
    unittest.main()
