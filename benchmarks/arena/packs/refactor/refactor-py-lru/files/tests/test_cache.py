import unittest

from svc.cache import SimpleCache, cached
from svc.debug import dump


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class CacheTest(unittest.TestCase):
    def test_ttl(self):
        clock = FakeClock()
        c = SimpleCache(max_size=4, ttl=10, now=clock)
        c.set("a", 1)
        clock.t = 9
        self.assertEqual(c.get("a"), 1)
        clock.t = 10
        self.assertIsNone(c.get("a"))
        self.assertEqual((c.hits, c.misses), (1, 1))

    def test_get_or_set_none(self):
        c = SimpleCache()
        calls = []
        for _ in range(3):
            c.get_or_set("k", lambda: calls.append(1))
        self.assertEqual(len(calls), 1)

    def test_prefix_and_delete(self):
        c = SimpleCache()
        for k in ("u:1", "u:2", "v:1", 7):
            c.set(k, k)
        self.assertEqual(c.invalidate_prefix("u:"), 2)
        self.assertTrue(c.delete("v:1"))
        self.assertFalse(c.delete("v:1"))
        self.assertEqual(c.size(), 1)

    def test_decorator(self):
        calls = []

        @cached(max_size=8)
        def f(x, y=0):
            calls.append((x, y))
            return x + y

        self.assertEqual((f(1), f(1), f(1, y=2)), (1, 1, 3))
        self.assertEqual(len(calls), 2)
        f.cache_clear()
        f(1)
        self.assertEqual(len(calls), 3)

    def test_dump(self):
        c = SimpleCache()
        c.set("b", 2)
        c.set("a", 1)
        self.assertEqual(dump(c), ["a=1", "b=2"])


if __name__ == "__main__":
    unittest.main()
