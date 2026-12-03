import unittest

from logwatch.events import Event
from logwatch.rules import ThresholdRule


def ev(ts, host="a", level="ERROR", msg="boom"):
    return Event(ts, host, level, msg)


class ThresholdTest(unittest.TestCase):
    def test_fires_at_threshold(self):
        rule = ThresholdRule("r", window=60, threshold=3, match={"level": "error"})
        alerts = rule.evaluate([ev(0), ev(10), ev(59)])
        self.assertEqual([(a.ts, a.count) for a in alerts], [(0, 3)])

    def test_windows_are_half_open(self):
        rule = ThresholdRule("r", window=60, threshold=2)
        self.assertEqual(rule.evaluate([ev(59), ev(60)]), [])

    def test_group_by_host(self):
        rule = ThresholdRule("r", window=60, threshold=2, group_by="host")
        alerts = rule.evaluate([ev(1, "a"), ev(2, "b"), ev(3, "a")])
        self.assertEqual([(a.key, a.count) for a in alerts], [("a", 2)])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            ThresholdRule("r", window=0, threshold=1)
