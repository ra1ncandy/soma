import json
import os
import unittest

from logwatch import engine, loader, rules, schema
from logwatch.events import Event
from logwatch.rules import AbsenceRule, ThresholdRule

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ev(ts, host="a", level="ERROR", msg="boom"):
    return Event(ts, host, level, msg)


class RenamedParameterTest(unittest.TestCase):
    def test_threshold(self):
        rule = ThresholdRule("r", window_seconds=60, threshold=2, match={"level": "error"})
        self.assertEqual(rule.window_seconds, 60)
        self.assertEqual([(a.ts, a.count) for a in rule.evaluate([ev(1), ev(2), ev(61)])], [(0, 2)])

    def test_positional_order_is_unchanged(self):
        rule = ThresholdRule("r", 30, 2)
        self.assertEqual((rule.window_seconds, rule.threshold), (30, 2))
        self.assertEqual(AbsenceRule("q", 45).window_seconds, 45)

    def test_absence(self):
        rule = AbsenceRule("q", window_seconds=60, match={"host": "a"})
        self.assertEqual([a.ts for a in rule.evaluate([ev(0, "a"), ev(130, "b")])], [60, 120])

    def test_old_keyword_is_gone(self):
        with self.assertRaises(TypeError):
            ThresholdRule("r", window=60, threshold=2)
        with self.assertRaises(TypeError):
            AbsenceRule("q", window=60)

    def test_validation_still_applies(self):
        with self.assertRaises(ValueError):
            ThresholdRule("r", window_seconds=0, threshold=1)
        with self.assertRaises(ValueError):
            AbsenceRule("q", window_seconds=-1)


class ConfigTest(unittest.TestCase):
    def test_new_key_builds_both_types(self):
        built = loader.build_rules([
            {"type": "threshold", "name": "t", "window_seconds": 60, "threshold": 2, "group_by": "host"},
            {"type": "absence", "name": "q", "window_seconds": 120, "match": {"host": "a"}, "severity": "critical"},
        ])
        self.assertEqual([r.window_seconds for r in built], [60, 120])
        self.assertEqual(built[1].severity, "critical")

    def test_old_key_is_rejected(self):
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "threshold", "name": "t", "window": 60, "threshold": 2}])
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "absence", "name": "q", "window": 60}])

    def test_missing_field_is_still_an_error(self):
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "threshold", "name": "t", "window_seconds": 60}])
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "absence", "name": "q"}])

    def test_schema(self):
        self.assertIn("window_seconds", schema.SCHEMA["threshold"]["required"])
        self.assertIn("window_seconds", schema.SCHEMA["absence"]["required"])
        self.assertNotIn("window", schema.SCHEMA["threshold"]["required"])

    def test_example_config_uses_the_new_key(self):
        with open(os.path.join(ROOT, "config", "rules.json")) as f:
            entries = json.load(f)
        self.assertGreaterEqual(len(entries), 2)
        for entry in entries:
            self.assertIn("window_seconds", entry)
            self.assertNotIn("window", entry)
        self.assertEqual(len(loader.build_rules(entries)), len(entries))
        self.assertEqual(sorted(rules.RULE_TYPES), ["absence", "threshold"])

    def test_engine(self):
        built = loader.build_rules([{"type": "threshold", "name": "t", "window_seconds": 60, "threshold": 2}])
        self.assertEqual(len(engine.run([ev(1), ev(2)], built)), 1)


class DocsTest(unittest.TestCase):
    def test_generated_docs_are_current(self):
        self.assertTrue(refgen.docs_in_sync(ROOT))
        with open(os.path.join(ROOT, "docs", "RULES.md")) as f:
            text = f.read()
        self.assertIn("Required: name, window_seconds, threshold\n", text)
        self.assertIn("Required: name, window_seconds\n", text)
        self.assertNotIn("Required: name, window,", text)
        self.assertNotIn("Required: name, window\n", text)
