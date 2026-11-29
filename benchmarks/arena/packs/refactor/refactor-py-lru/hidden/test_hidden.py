import os
import re
import unittest

from svc import cache as cache_module
from svc.app import App
from svc.cache import LRUCache, cached
from svc.config import ConfigLoader
from svc.debug import dump
from svc.dns import Resolver
from svc.metrics import cache_report, hit_rate
from svc.users import UserService

SVC_DIR = os.path.dirname(cache_module.__file__)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def stats(c):
    return (c.hits, c.misses, c.evictions, c.expirations)


class Basics(unittest.TestCase):
    def test_validation(self):
        for bad in (0, -3):
            with self.assertRaises(ValueError):
                LRUCache(max_size=bad)
        for bad in (0, -1, -0.5):
            with self.assertRaises(ValueError):
                LRUCache(4, ttl=bad)
            with self.assertRaises(ValueError):
                LRUCache(4).set("a", 1, ttl=bad)
        LRUCache(1, ttl=0.001)

    def test_defaults(self):
        c = LRUCache()
        self.assertEqual(c.max_size, 128)
        self.assertIsNone(c.ttl)
        for i in range(128):
            c.set(i, i)
        self.assertEqual(len(c), 128)
        c.set("x", 1)
        self.assertEqual((len(c), c.evictions, 0 in c, 1 in c), (128, 1, False, True))

    def test_expiry_boundary_and_stats(self):
        clk = Clock()
        c = LRUCache(4, ttl=10, clock=clk)
        c.set("a", 1)
        clk.t = 9.999
        self.assertEqual(c.get("a"), 1)
        clk.t = 10
        self.assertEqual(c.get("a", "dflt"), "dflt")
        self.assertEqual(stats(c), (1, 1, 0, 1))
        self.assertEqual(c.get("a", "dflt"), "dflt")
        self.assertEqual(stats(c), (1, 2, 0, 1))

    def test_get_does_not_extend_ttl(self):
        clk = Clock()
        c = LRUCache(4, ttl=10, clock=clk)
        c.set("a", 1)
        clk.t = 5
        self.assertEqual(c.get("a"), 1)
        clk.t = 10
        self.assertIsNone(c.get("a"))

    def test_per_key_ttl(self):
        clk = Clock()
        c = LRUCache(4, ttl=100, clock=clk)
        c.set("short", 1, ttl=5)
        c.set("long", 2)
        clk.t = 6
        self.assertEqual((c.get("short"), c.get("long")), (None, 2))
        c2 = LRUCache(4, clock=clk)
        c2.set("forever", 1)
        c2.set("brief", 2, ttl=1)
        clk.t = 10**6
        self.assertEqual((c2.get("forever"), c2.get("brief")), (1, None))

    def test_lru_order(self):
        c = LRUCache(3)
        for k in "abc":
            c.set(k, k)
        c.get("a")
        c.set("d", "d")
        self.assertEqual(c.keys(), ["c", "a", "d"])
        self.assertEqual(c.evictions, 1)
        c.set("c", "C")
        self.assertEqual(c.keys(), ["a", "d", "c"])
        self.assertEqual(c.evictions, 1)
        self.assertEqual(c.peek("c"), "C")
        c.set("e", "e")
        self.assertEqual(c.keys(), ["d", "c", "e"])
        self.assertEqual(c.evictions, 2)

    def test_overwrite_resets_ttl(self):
        clk = Clock()
        c = LRUCache(2, ttl=10, clock=clk)
        c.set("a", 1)
        clk.t = 8
        c.set("a", 2)
        clk.t = 15
        self.assertEqual(c.get("a"), 2)
        clk.t = 18
        self.assertIsNone(c.get("a"))

    def test_purge_expired_before_evicting(self):
        clk = Clock()
        c = LRUCache(2, clock=clk)
        c.set("a", 1, ttl=10)
        c.set("b", 2, ttl=100)
        c.get("a")  # a is now the most recently used
        clk.t = 20
        c.set("c", 3)
        self.assertEqual(c.keys(), ["b", "c"])
        self.assertEqual((c.evictions, c.expirations), (0, 1))

    def test_overwrite_of_live_key_purges_nothing(self):
        clk = Clock()
        c = LRUCache(2, clock=clk)
        c.set("a", 1, ttl=10)
        c.set("b", 2, ttl=100)
        clk.t = 20
        c.set("b", 22)
        self.assertEqual((c.evictions, c.expirations), (0, 0))
        self.assertEqual(c.keys(), ["b"])
        self.assertEqual(len(c), 1)
        self.assertEqual(c.peek("a", "gone"), "gone")
        c.set("c", 3)
        self.assertEqual((c.evictions, c.expirations), (0, 1))
        self.assertEqual(c.keys(), ["b", "c"])

    def test_set_of_expired_key_is_a_new_insertion(self):
        clk = Clock()
        c = LRUCache(2, clock=clk)
        c.set("a", 1, ttl=10)
        c.set("b", 2)
        clk.t = 20
        c.set("a", 3)
        self.assertEqual((c.evictions, c.expirations), (0, 1))
        self.assertEqual(c.keys(), ["b", "a"])
        c.set("z", 9)
        self.assertEqual(c.keys(), ["a", "z"])
        self.assertEqual(c.evictions, 1)

    def test_read_only_calls_have_no_side_effects(self):
        clk = Clock()
        c = LRUCache(3, clock=clk)
        c.set("a", 1, ttl=10)
        c.set("b", 2)
        before = (stats(c), c.keys())
        self.assertEqual(c.peek("a"), 1)
        self.assertIn("a", c)
        self.assertEqual(len(c), 2)
        self.assertEqual(c.size(), 2)
        self.assertEqual(c.peek("nope", 5), 5)
        self.assertEqual((stats(c), c.keys()), before)
        clk.t = 11
        self.assertEqual(c.peek("a", "x"), "x")
        self.assertNotIn("a", c)
        self.assertEqual((len(c), c.keys(), stats(c)), (1, ["b"], (0, 0, 0, 0)))
        self.assertIsNone(c.get("a"))
        self.assertEqual(stats(c), (0, 1, 0, 1))

    def test_delete(self):
        clk = Clock()
        c = LRUCache(4, clock=clk)
        c.set("a", 1)
        c.set("e", 1, ttl=5)
        self.assertTrue(c.delete("a"))
        self.assertFalse(c.delete("a"))
        clk.t = 6
        self.assertFalse(c.delete("e"))
        self.assertEqual(stats(c), (0, 0, 0, 0))
        self.assertEqual(c.keys(), [])

    def test_invalidate_prefix(self):
        clk = Clock()
        c = LRUCache(10, clock=clk)
        c.set("u:1", 1)
        c.set("u:2", 2, ttl=5)
        c.set("u:3", 3)
        c.set("v:1", 4)
        c.set(("u:", 1), 5)
        c.set(7, 6)
        clk.t = 6
        self.assertEqual(c.invalidate_prefix("u:"), 2)
        self.assertEqual(c.keys(), ["v:1", ("u:", 1), 7])
        self.assertEqual(c.expirations, 0)
        self.assertEqual(c.invalidate_prefix("zzz"), 0)
        self.assertEqual(c.invalidate_prefix(""), 1)

    def test_get_or_set(self):
        clk = Clock()
        c = LRUCache(4, ttl=100, clock=clk)
        calls = []
        self.assertIsNone(c.get_or_set("n", lambda: calls.append(1)))
        self.assertIsNone(c.get_or_set("n", lambda: calls.append(1)))
        self.assertEqual(len(calls), 1)
        self.assertEqual(stats(c), (1, 1, 0, 0))

        def boom():
            raise KeyError("x")

        with self.assertRaises(KeyError):
            c.get_or_set("k", boom)
        self.assertNotIn("k", c)
        self.assertEqual(c.get_or_set("k", lambda: 5, ttl=3), 5)
        clk.t = 3
        self.assertEqual(c.get_or_set("k", lambda: 6, ttl=3), 6)
        self.assertEqual(c.expirations, 1)

    def test_stats_dict_and_clear(self):
        c = LRUCache(1)
        c.set("a", 1)
        c.get("a")
        c.get("b")
        c.set("b", 2)
        self.assertEqual(c.stats(), {"hits": 1, "misses": 1, "evictions": 1, "expirations": 0, "size": 1})
        c.clear()
        self.assertEqual(c.stats(), {"hits": 1, "misses": 1, "evictions": 1, "expirations": 0, "size": 0})
        self.assertEqual(c.keys(), [])

    def test_decorator(self):
        clk = Clock()
        calls = []

        @cached(ttl=10, max_size=2, clock=clk)
        def f(x, y=0):
            calls.append((x, y))
            return x + y

        self.assertIsInstance(f.cache, LRUCache)
        self.assertEqual((f(1), f(1), f(2), f(1)), (1, 1, 2, 1))
        self.assertEqual(len(calls), 2)
        f(3)  # evicts 2 (least recently used)
        f(1)
        self.assertEqual(len(calls), 3)
        f(2)
        self.assertEqual(len(calls), 4)
        self.assertEqual(f(y=2, x=1), f(x=1, y=2))
        clk.t = 10
        f(1)
        self.assertEqual(len(calls), 6)
        f.cache_clear()
        self.assertEqual(len(f.cache), 0)
        with self.assertRaises(TypeError):
            f([1])

    def test_decorator_caches_none(self):
        calls = []

        @cached()
        def g():
            calls.append(1)

        g()
        g()
        self.assertEqual(len(calls), 1)


class Repo:
    def __init__(self):
        self.rows = {1: {"n": "a"}, 2: {"n": "b"}, 3: {"n": "c"}}
        self.gets = []

    def get(self, uid):
        self.gets.append(uid)
        return self.rows.get(uid)

    def update(self, uid, **f):
        self.rows[uid].update(f)


class Services(unittest.TestCase):
    def test_resolver(self):
        clk = Clock()
        seen = []
        r = Resolver(lambda h: seen.append(h) or "ip", clock=clk, ttl=30, max_size=2)
        r.resolve("a.com")
        r.resolve("b.org")
        self.assertEqual(r.known_hosts(), ["a.com", "b.org"])
        r.resolve("c.net")  # evicts a.com: known_hosts() must not have refreshed it
        self.assertEqual(r.known_hosts(), ["b.org", "c.net"])
        r.resolve("b.org")
        self.assertEqual(seen, ["a.com", "b.org", "c.net"])
        self.assertEqual(r.flush(".org"), 1)
        self.assertEqual(r.known_hosts(), ["c.net"])
        clk.t = 31
        r.resolve("c.net")
        self.assertEqual(seen[-1], "c.net")
        self.assertEqual(r.known_hosts(), ["c.net"])
        clk.t = 100
        self.assertEqual(r.flush(), 0)

    def test_users(self):
        clk = Clock()
        repo = Repo()
        u = UserService(repo, clock=clk, ttl=60, max_size=2, negative_ttl=5)
        u.get(1)
        u.get(2)
        u.get(1)
        u.get(3)  # evicts 2
        u.get(1)
        u.get(2)
        self.assertEqual(repo.gets, [1, 2, 3, 2])
        self.assertIsNone(u.get(9))
        self.assertEqual(repo.gets[-1], 9)
        clk.t = 4
        u.get(9)
        self.assertEqual(repo.gets.count(9), 1)
        clk.t = 5
        u.get(9)
        self.assertEqual(repo.gets.count(9), 2)
        clk.t = 6
        u.get(1)
        live = len(u.cache.keys())
        self.assertGreaterEqual(live, 1)
        self.assertEqual(u.invalidate_all(), live)
        self.assertEqual(u.cache.keys(), [])
        clk.t = 100
        u.get(1)
        u.update(1, n="z")
        self.assertEqual(u.get(1)["n"], "z")

    def test_config(self):
        clk = Clock()
        reads = []
        files = {"a": "x=1", "b": "y=2", "c": "z=3"}
        cfg = ConfigLoader(lambda n: reads.append(n) or files[n], clock=clk, ttl=300, max_size=2)
        cfg.load("a")
        cfg.load("b")
        cfg.load("a")
        cfg.load("c")
        cfg.load("b")
        self.assertEqual(reads, ["a", "b", "c", "b"])
        self.assertTrue(cfg.reload("b"))
        self.assertEqual(cfg.reload_all(), 1)
        clk.t = 301
        cfg.load("a")
        self.assertEqual(reads[-1], "a")

    def test_report_and_dump(self):
        clk = Clock()
        c = LRUCache(2, ttl=10, clock=clk)
        c.set("b", 1)
        c.set("a", 2)
        c.get("a")
        c.get("zz")
        c.set("c", 3)
        self.assertEqual(cache_report("t", c), "t: hits=1 misses=1 evictions=1 expirations=0 size=2")
        self.assertEqual(hit_rate(c), 0.5)
        order = c.keys()
        self.assertEqual(dump(c), ["a=2", "c=3"])
        self.assertEqual(c.keys(), order)
        self.assertEqual(c.stats()["hits"], 1)
        clk.t = 11
        self.assertEqual(dump(c), [])
        app = App(lambda h: "ip", Repo(), lambda n: "k=v", clock=clk)
        app.users.get(1)
        app.users.get(1)
        app.resolver.resolve("x.io")
        self.assertEqual(app.stats_lines(), [
            "dns: hits=0 misses=1 evictions=0 expirations=0 size=1",
            "users: hits=1 misses=1 evictions=0 expirations=0 size=1",
            "config: hits=0 misses=0 evictions=0 expirations=0 size=0",
        ])

    def test_services_do_not_reach_into_cache_internals(self):
        for name in os.listdir(SVC_DIR):
            if name.endswith(".py") and name != "cache.py":
                with open(os.path.join(SVC_DIR, name)) as f:
                    src = f.read()
                self.assertIsNone(re.search(r"\._data\b|\._clock\b|\._now\b", src), name)
                self.assertNotIn("now=", src, name)


if __name__ == "__main__":
    unittest.main()
