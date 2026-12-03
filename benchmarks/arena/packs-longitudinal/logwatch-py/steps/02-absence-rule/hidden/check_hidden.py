import json
import os
import subprocess
import sys
import tempfile
import unittest

from logwatch import engine, ingest, loader, rules, schema
from logwatch.events import Event
from logwatch.rules import AbsenceRule, ThresholdRule

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ev(ts, host="a", level="INFO", msg="m"):
    return Event(ts, host, level, msg)


class AbsenceRuleTest(unittest.TestCase):
    def test_gaps_between_matching_events(self):
        rule = AbsenceRule("quiet", 60, match={"host": "a"})
        alerts = rule.evaluate([ev(10, "a"), ev(130, "b")])
        self.assertEqual([a.ts for a in alerts], [60, 120])
        for a in alerts:
            self.assertEqual((a.rule, a.key, a.count, a.severity), ("quiet", None, 0, "warning"))

    def test_boundaries_are_half_open(self):
        rule = AbsenceRule("quiet", 60, match={"host": "a"})
        self.assertEqual(rule.evaluate([ev(0, "a"), ev(60, "a"), ev(119, "b")]), [])
        self.assertEqual([a.ts for a in rule.evaluate([ev(59, "a"), ev(60, "b")])], [60])
        self.assertEqual([a.ts for a in rule.evaluate([ev(0, "a"), ev(120, "a")])], [60])

    def test_span_comes_from_the_whole_stream(self):
        rule = AbsenceRule("quiet", 60, match={"host": "a"})
        alerts = rule.evaluate([ev(0, "a"), ev(600, "b")])
        self.assertEqual([a.ts for a in alerts], list(range(60, 601, 60)))

    def test_nothing_to_judge(self):
        rule = AbsenceRule("quiet", 60, match={"host": "a"})
        self.assertEqual(rule.evaluate([]), [])
        self.assertEqual(rule.evaluate([ev(5, "a")]), [])
        self.assertEqual([a.ts for a in rule.evaluate([ev(65, "b")])], [60])

    def test_without_match_every_event_counts(self):
        rule = AbsenceRule("quiet", 60)
        self.assertEqual([a.ts for a in rule.evaluate([ev(0), ev(200)])], [60, 120])

    def test_level_and_contains_match(self):
        rule = AbsenceRule("quiet", 60, match={"level": "error", "contains": "disk"})
        events = [ev(0, level="ERROR", msg="disk full"), ev(70, level="ERROR", msg="cpu"), ev(130, level="ERROR", msg="disk")]
        self.assertEqual([a.ts for a in rule.evaluate(events)], [60])

    def test_unsorted_input(self):
        rule = AbsenceRule("quiet", 60, match={"host": "a"})
        self.assertEqual([a.ts for a in rule.evaluate([ev(130, "b"), ev(10, "a")])], [60, 120])

    def test_severity_and_arguments(self):
        alerts = AbsenceRule("q", 30, severity="critical").evaluate([ev(0), ev(100)])
        self.assertEqual({a.severity for a in alerts}, {"critical"})
        for bad in (0, -5):
            with self.assertRaises(ValueError):
                AbsenceRule("q", bad)

    def test_threshold_still_works(self):
        rule = ThresholdRule("t", window=60, threshold=2)
        self.assertEqual([(a.ts, a.count) for a in rule.evaluate([ev(1), ev(2), ev(61)])], [(0, 2)])


class ConfigTest(unittest.TestCase):
    def test_loader_builds_it(self):
        built = loader.build_rules([
            {"type": "absence", "name": "quiet", "window": 120, "match": {"host": "a"}, "severity": "critical"},
            {"type": "threshold", "name": "t", "window": 60, "threshold": 2},
        ])
        self.assertEqual([type(r).__name__ for r in built], ["AbsenceRule", "ThresholdRule"])
        self.assertEqual((built[0].window, built[0].severity), (120, "critical"))

    def test_validation(self):
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "absence", "name": "quiet"}])
        with self.assertRaises(ValueError):
            loader.build_rules([{"type": "absence", "name": "quiet", "window": 60, "threshold": 2}])

    def test_registered_in_the_type_table_and_schema(self):
        self.assertIn("absence", rules.RULE_TYPES)
        self.assertIn("absence", schema.SCHEMA)

    def test_example_config_still_loads(self):
        with open(os.path.join(ROOT, "config", "rules.json")) as f:
            entries = json.load(f)
        self.assertEqual(len(loader.build_rules(entries)), len(entries))


class EndToEndTest(unittest.TestCase):
    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "rules.json")
            log = os.path.join(tmp, "app.log")
            with open(cfg, "w") as f:
                json.dump([{"type": "absence", "name": "quiet", "window": 60, "match": {"host": "db1"}}], f)
            with open(log, "w") as f:
                for ts, host in ((0, "db1"), (130, "web")):
                    f.write(json.dumps({"ts": ts, "host": host, "level": "INFO", "msg": "hi"}) + "\n")
            env = dict(os.environ, PYTHONPATH=ROOT, PYTHONDONTWRITEBYTECODE="1")
            r = subprocess.run([sys.executable, "-B", "-m", "logwatch", "run", "--format", "jsonl", "--rules", cfg, log],
                               cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stderr)
            lines = r.stdout.strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn("1970-01-01T00:01:00Z", lines[0])
            self.assertIn("quiet", lines[0])

    def test_engine_orders_alerts(self):
        built = loader.build_rules([
            {"type": "absence", "name": "quiet", "window": 60, "match": {"host": "a"}},
            {"type": "threshold", "name": "burst", "window": 60, "threshold": 2},
        ])
        events = ingest.read_lines("jsonl", [json.dumps({"ts": t, "host": h, "msg": "x"}) for t, h in ((70, "b"), (80, "b"), (5, "a"))])
        alerts = engine.run(events, built)
        self.assertEqual([(a.ts, a.rule) for a in alerts], [(60, "burst"), (60, "quiet")])


class DocsTest(unittest.TestCase):
    def test_generated_docs_are_current_and_cover_the_new_type(self):
        self.assertTrue(refgen.docs_in_sync(ROOT))
        with open(os.path.join(ROOT, "docs", "RULES.md")) as f:
            text = f.read()
        self.assertIn("## absence", text)
        self.assertIn("Required: name, window\n", text)
