import unittest

from logwatch import engine, ingest, loader, parsers


class IngestTest(unittest.TestCase):
    def test_sorted_and_blank_lines_skipped(self):
        lines = ['{"ts": 20, "msg": "b"}', "", '{"ts": 10, "msg": "a"}']
        self.assertEqual([e.message for e in ingest.read_lines("jsonl", lines)], ["a", "b"])

    def test_error_names_the_line(self):
        with self.assertRaises(parsers.ParseError) as cm:
            ingest.read_lines("jsonl", ['{"ts": 1}', "oops"])
        self.assertIn("line 2", str(cm.exception))

    def test_unknown_format(self):
        with self.assertRaises(ValueError):
            ingest.read_lines("xml", [])

    def test_agent_retries_are_dropped(self):
        lines = ["a|E|1760000000100|x", "a|E|1760000000100|x", "a|E|1760000000101|x", "b|E|1760000000100|x"]
        self.assertEqual(len(ingest.read_lines("agent", lines)), 3)

    def test_end_to_end(self):
        lines = ['{"ts": %d, "host": "a", "level": "ERROR", "msg": "x"}' % t for t in (0, 1, 2)]
        rules = loader.build_rules([{"type": "threshold", "name": "r", "window_seconds": 60, "threshold": 3}])
        self.assertEqual(len(engine.run(ingest.read_lines("jsonl", lines), rules)), 1)
