import json
import os
import subprocess
import sys
import tempfile
import unittest

from logwatch import engine, ingest, loader, parsers, timeutil

from . import refgen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AgentLineTest(unittest.TestCase):
    def test_fields(self):
        e = parsers.parse_agent_line("web1|E|1760000000999|disk full | retrying")
        self.assertEqual((e.ts, e.host, e.level, e.message), (1760000000, "web1", "ERROR", "disk full | retrying"))
        self.assertEqual(e.fields, {"ms": 1760000000999})
        self.assertIsInstance(e.ts, int)

    def test_levels(self):
        for letter, name in (("E", "ERROR"), ("W", "WARNING"), ("I", "INFO"), ("D", "DEBUG")):
            self.assertEqual(parsers.parse_agent_line("h|%s|1760000000000|m" % letter).level, name)

    def test_milliseconds_are_floored_to_seconds(self):
        self.assertEqual(parsers.parse_agent_line("h|I|1760000000000|m").ts, 1760000000)
        self.assertEqual(parsers.parse_agent_line("h|I|1760000000999|m").ts, 1760000000)
        self.assertEqual(parsers.parse_agent_line("h|I|1760000001000|m").ts, 1760000001)
        self.assertEqual(parsers.parse_agent_line("h|I|1500|m").ts, 1)

    def test_message_forms(self):
        self.assertEqual(parsers.parse_agent_line("h|I|1000|").message, "")
        self.assertEqual(parsers.parse_agent_line("h|I|1000|a|b|c").message, "a|b|c")

    def test_malformed(self):
        for bad in ("", "web1|E|123", "web1|X|1760000000999|m", "web1|e|1760000000999|m", "web1|E|soon|m",
                    "web1|E||m", "web1|EE|1000|m"):
            with self.assertRaises(parsers.ParseError, msg=bad):
                parsers.parse_agent_line(bad)

    def test_registered(self):
        self.assertIs(parsers.PARSERS["agent"], parsers.parse_agent_line)

    def test_other_formats_untouched(self):
        self.assertEqual(parsers.parse_jsonl_line('{"ts": 5, "msg": "x"}').ts, 5)
        line = '1.2.3.4 - - [09/Oct/2025:10:53:20 +0200] "GET / HTTP/1.1" 200 5'
        self.assertEqual(parsers.parse_access_line(line).ts, 1760000000)
        self.assertEqual(timeutil.from_millis(1999), 1)


class IngestTest(unittest.TestCase):
    def test_retries_are_dropped_everywhere_in_the_stream(self):
        lines = [
            "a|E|1760000000100|x",
            "b|E|1760000000100|x",   # other host: kept
            "a|W|1760000000100|x",   # other level: kept
            "a|E|1760000000101|x",   # one ms later: kept
            "a|E|1760000000100|y",   # other message: kept
            "a|E|1760000000100|x",   # exact repeat: dropped
            "",
            "b|E|1760000000100|x",   # exact repeat, not adjacent: dropped
        ]
        events = ingest.read_lines("agent", lines)
        self.assertEqual(len(events), 5)
        self.assertEqual([(e.host, e.level, e.fields["ms"], e.message) for e in events if e.fields["ms"] == 1760000000100],
                         [("a", "ERROR", 1760000000100, "x"), ("b", "ERROR", 1760000000100, "x"),
                          ("a", "WARNING", 1760000000100, "x"), ("a", "ERROR", 1760000000100, "y")])

    def test_sorted_by_time(self):
        events = ingest.read_lines("agent", ["a|I|5000|late", "a|I|1000|early"])
        self.assertEqual([e.message for e in events], ["early", "late"])

    def test_errors_name_the_line(self):
        with self.assertRaises(parsers.ParseError) as cm:
            ingest.read_lines("agent", ["a|I|1000|ok", "a|I|soon|bad"])
        self.assertIn("line 2", str(cm.exception))

    def test_other_formats_keep_repeats(self):
        line = '{"ts": 5, "host": "a", "msg": "x"}'
        self.assertEqual(len(ingest.read_lines("jsonl", [line, line])), 2)


class EndToEndTest(unittest.TestCase):
    def run_cli(self, lines, threshold):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "rules.json")
            log = os.path.join(tmp, "agent.log")
            with open(cfg, "w") as f:
                json.dump([{"type": "threshold", "name": "errs", "window_seconds": 60, "threshold": threshold,
                            "match": {"level": "error"}}], f)
            with open(log, "w") as f:
                f.write("\n".join(lines) + "\n")
            env = dict(os.environ, PYTHONPATH=ROOT, PYTHONDONTWRITEBYTECODE="1")
            return subprocess.run([sys.executable, "-B", "-m", "logwatch", "run", "--format", "agent", "--rules", cfg, log],
                                  cwd=ROOT, env=env, capture_output=True, text=True)

    def test_cli_counts_distinct_lines(self):
        lines = ["a|E|60001|x", "a|E|60001|x", "a|E|60002|x", "a|E|119999|x"]
        r = self.run_cli(lines, 3)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("1970-01-01T00:01:00Z", r.stdout)
        self.assertIn("3 matching events", r.stdout)
        self.assertEqual(self.run_cli(lines, 4).returncode, 0)

    def test_boundary_second_goes_to_the_next_window(self):
        r = self.run_cli(["a|E|59999|x", "a|E|60000|x"], 2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class RepoStateTest(unittest.TestCase):
    def test_example_config_and_docs(self):
        with open(os.path.join(ROOT, "config", "rules.json")) as f:
            entries = json.load(f)
        self.assertEqual(len(loader.build_rules(entries)), len(entries))
        self.assertTrue(refgen.docs_in_sync(ROOT))
        self.assertEqual(engine.run([], loader.build_rules(entries)), [])
