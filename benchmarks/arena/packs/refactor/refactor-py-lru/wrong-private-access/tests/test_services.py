import unittest

from svc.app import App
from svc.geo import CALLS, country_of
from tests.test_cache import FakeClock


class Repo:
    def __init__(self):
        self.rows = {1: {"name": "ann"}}
        self.gets = 0

    def get(self, uid):
        self.gets += 1
        return self.rows.get(uid)

    def update(self, uid, **fields):
        self.rows[uid].update(fields)


class ServicesTest(unittest.TestCase):
    def make(self):
        self.clock = FakeClock()
        self.repo = Repo()
        self.lookups = []
        self.files = {"a": "x = 1\n# c\ny=2", "b": "z=3"}
        return App(lambda h: self.lookups.append(h) or "1.2.3.4", self.repo, lambda n: self.files[n],
                   clock=self.clock)

    def test_users(self):
        app = self.make()
        self.assertEqual(app.users.get(1)["name"], "ann")
        app.users.get(1)
        self.assertEqual(self.repo.gets, 1)
        app.users.update(1, name="bob")
        self.assertEqual(app.users.get(1)["name"], "bob")
        self.assertIsNone(app.users.get(2))
        self.clock.t = 4
        app.users.get(2)
        self.assertEqual(self.repo.gets, 3)
        self.clock.t = 6
        app.users.get(2)
        self.assertEqual(self.repo.gets, 4)

    def test_dns_and_config(self):
        app = self.make()
        app.resolver.resolve("Example.com.")
        app.resolver.resolve("example.com")
        self.assertEqual(self.lookups, ["example.com"])
        self.assertEqual(app.resolver.flush("com"), 1)
        self.assertEqual(app.config.load("a"), {"x": "1", "y": "2"})
        self.assertEqual(app.config.reload_all(), 1)

    def test_stats_and_geo(self):
        app = self.make()
        app.users.get(1)
        app.users.get(1)
        self.assertEqual(app.stats_lines()[1], "users: hits=1 misses=1 evictions=0 expirations=0 size=1")
        CALLS.clear()
        country_of("8.8.")
        country_of("8.8.")
        self.assertEqual(CALLS, ["8.8."])


if __name__ == "__main__":
    unittest.main()
