import datetime
import unittest

from taskbook.parser import ParseError, parse_line, parse_task
from taskbook.render import format_task


class ParserTest(unittest.TestCase):
    def test_full(self):
        t = parse_task("Buy milk due:2024-05-01 p:2 #home #errand #home @alice", 7)
        self.assertEqual(t.title, "Buy milk")
        self.assertEqual(t.due, datetime.date(2024, 5, 1))
        self.assertEqual((t.priority, t.tags, t.assignee), (2, ("home", "errand"), "alice"))

    def test_errors(self):
        for text, msg in [("due:2024-05-01", "empty title"), ("x due:2024-13-01", "bad due: due:2024-13-01"),
                          ("x p:9", "bad priority: p:9"), ("x @a @b", "duplicate assignee"),
                          ("x due:2024-05-01 due:2024-05-02", "duplicate due")]:
            with self.assertRaises(ParseError) as cm:
                parse_task(text, 1)
            self.assertEqual(str(cm.exception), msg)

    def test_roundtrip(self):
        line = "[x] 12 Buy milk due:2024-05-01 p:2 #home @alice"
        self.assertEqual(format_task(parse_line(line)), line)


if __name__ == "__main__":
    unittest.main()
