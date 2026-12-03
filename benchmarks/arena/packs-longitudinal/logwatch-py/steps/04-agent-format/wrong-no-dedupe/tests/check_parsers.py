import unittest

from logwatch import parsers


class JsonlTest(unittest.TestCase):
    def test_record(self):
        e = parsers.parse_jsonl_line('{"ts": 1760000000, "host": "a1", "level": "warn", "msg": "slow"}')
        self.assertEqual((e.ts, e.host, e.level, e.message), (1760000000, "a1", "WARNING", "slow"))

    def test_iso_ts(self):
        e = parsers.parse_jsonl_line('{"ts": "2025-10-09T10:53:20+02:00", "msg": "x"}')
        self.assertEqual(e.ts, 1760000000)

    def test_bad_line(self):
        with self.assertRaises(parsers.ParseError):
            parsers.parse_jsonl_line("not json")


class AccessTest(unittest.TestCase):
    def test_utc_line(self):
        line = '10.0.0.5 - - [09/Oct/2025:08:53:20 +0000] "GET /health HTTP/1.1" 502 120'
        e = parsers.parse_access_line(line)
        self.assertEqual((e.ts, e.host, e.level, e.message), (1760000000, "10.0.0.5", "ERROR", "GET /health 502"))
        self.assertEqual(e.fields["status"], 502)

    def test_zone_offsets_are_applied(self):
        for when in ("10:53:20 +0200", "03:53:20 -0500", "14:23:20 +0530", "08:53:20 +0000"):
            line = '10.0.0.5 - - [09/Oct/2025:%s] "GET / HTTP/1.1" 200 5' % when
            self.assertEqual(parsers.parse_access_line(line).ts, 1760000000, when)

    def test_ok_status_is_info(self):
        line = '10.0.0.5 - - [09/Oct/2025:08:53:20 +0000] "GET / HTTP/1.1" 200 5'
        self.assertEqual(parsers.parse_access_line(line).level, "INFO")

    def test_garbage(self):
        with self.assertRaises(parsers.ParseError):
            parsers.parse_access_line("hello")


class AgentTest(unittest.TestCase):
    def test_line(self):
        e = parsers.parse_agent_line("web1|E|1760000000999|disk full | retrying")
        self.assertEqual((e.ts, e.host, e.level, e.message), (1760000000, "web1", "ERROR", "disk full | retrying"))
        self.assertEqual(e.fields, {"ms": 1760000000999})

    def test_bad_lines(self):
        for bad in ("web1|E|123", "web1|X|1760000000999|m", "web1|E|soon|m"):
            with self.assertRaises(parsers.ParseError):
                parsers.parse_agent_line(bad)
