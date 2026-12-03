import json
import os
import unittest

from logwatch import loader
from logwatch.rules import AbsenceRule, ThresholdRule

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LoaderTest(unittest.TestCase):
    def test_threshold(self):
        (rule,) = loader.build_rules([{"type": "threshold", "name": "r", "window": 60, "threshold": 2}])
        self.assertIsInstance(rule, ThresholdRule)
        self.assertEqual(rule.threshold, 2)

    def test_absence(self):
        (rule,) = loader.build_rules([{"type": "absence", "name": "quiet", "window": 120, "match": {"host": "a"}}])
        self.assertIsInstance(rule, AbsenceRule)
        self.assertEqual(rule.window, 120)

    def test_missing_and_unknown_fields(self):
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "threshold", "name": "r", "window": 60}])
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "threshold", "name": "r", "window": 60, "threshold": 2, "bogus": 1}])

    def test_example_config_loads_completely(self):
        with open(os.path.join(ROOT, "config", "rules.json")) as f:
            entries = json.load(f)
        self.assertEqual(len(loader.build_rules(entries)), len(entries))
