import io
import json
import os
import tempfile
import unittest

from reportkit import ColumnSpec, render_table, render_template
from reportkit.cli import main
from reportkit.locales import EN
from reportkit.summary import summarize

ROWS = [
    {"name": "north", "revenue": 123450, "growth": 0.125, "day": "2024-03-05"},
    {"name": "south", "revenue": 99, "growth": 0.5, "day": "2024-12-31"},
]


class RenderTest(unittest.TestCase):
    def test_template(self):
        self.assertEqual(render_template("{name}: {revenue:money} on {day:date}", ROWS[0], EN),
                         "north: $1,234.50 on Mar 05, 2024")

    def test_legacy_template_kind(self):
        self.assertEqual(render_template("{revenue:money}", ROWS[1], EN), "$0.99")

    def test_table(self):
        cols = [ColumnSpec("name"), ColumnSpec("revenue", "Revenue", "money")]
        self.assertEqual(render_table(ROWS, cols, EN),
                         "name   Revenue\n-----  ---------\nnorth  $1,234.50\nsouth      $0.99")

    def test_summary(self):
        self.assertEqual(summarize(ROWS, EN), ["Rows: 2", "Revenue: $1,235.49", "Average growth: 31.2%"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "d.json")
            with open(p, "w") as f:
                json.dump(ROWS, f)
            out = io.StringIO()
            main(["render", "--data", p, "--template", "{name} {revenue:money}"], out)
            self.assertEqual(out.getvalue(), "north $1,234.50\nsouth $0.99\n")
            out = io.StringIO()
            main(["render", "--data", p, "--template", "{name} {revenue:money}", "--locale", "de"], out)
            self.assertEqual(out.getvalue(), "north 1.234,50 €\nsouth 0,99 €\n")


if __name__ == "__main__":
    unittest.main()
