import unittest

from logwatch.events import Event
from logwatch.rules import AbsenceRule, ThresholdRule


def ev(ts, host="a", level="ERROR", msg="boom"):
    return Event(ts, host, level, msg)


class ThresholdTest(unittest.TestCase):
    def test_fires_at_threshold(self):
        rule = ThresholdRule("r", window_seconds=60, threshold=3, match={"level": "error"})
        alerts = rule.evaluate([ev(0), ev(10), ev(59)])
        self.assertEqual([(a.ts, a.count) for a in alerts], [(0, 3)])

    def test_windows_are_half_open(self):
        rule = ThresholdRule("r", window_seconds=60, threshold=2)
        self.assertEqual(rule.evaluate([ev(59), ev(60)]), [])

    def test_group_by_host(self):
        rule = ThresholdRule("r", window_seconds=60, threshold=2, group_by="host")
        alerts = rule.evaluate([ev(1, "a"), ev(2, "b"), ev(3, "a")])
        self.assertEqual([(a.key, a.count) for a in alerts], [("a", 2)])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            ThresholdRule("r", window_seconds=0, threshold=1)


class AbsenceTest(unittest.TestCase):
    def test_empty_windows_alert(self):
        rule = AbsenceRule("quiet", window_seconds=60, match={"host": "a"})
        alerts = rule.evaluate([ev(10, "a"), ev(130, "b")])
        self.assertEqual([(a.ts, a.count, a.key) for a in alerts], [(60, 0, None), (120, 0, None)])

    def test_no_events_no_alerts(self):
        self.assertEqual(AbsenceRule("quiet", window_seconds=60).evaluate([]), [])

    def test_boundary_belongs_to_the_later_window(self):
        rule = AbsenceRule("quiet", window_seconds=60, match={"host": "a"})
        alerts = rule.evaluate([ev(59, "a"), ev(60, "b")])
        self.assertEqual([a.ts for a in alerts], [60])
        self.assertEqual(rule.evaluate([ev(59, "a"), ev(60, "a")]), [])
