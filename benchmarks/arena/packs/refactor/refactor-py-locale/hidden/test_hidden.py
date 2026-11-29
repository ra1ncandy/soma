import inspect
import io
import json
import os
import contextlib
import tempfile
import unittest

from reportkit import ColumnSpec, format_value, formatters, register, render_table, render_template
from reportkit import registry
from reportkit.cli import main
from reportkit.export import count_line, to_csv
from reportkit.locales import DE, EN, FR, Locale, get_locale
from reportkit.plugins import units
from reportkit.plugins.loader import load_plugins
from reportkit.summary import summarize

ROWS = [
    {"name": "north", "revenue": 123450, "growth": 0.125, "day": "2024-03-05", "size": 1536},
    {"name": "south", "revenue": 99, "growth": 0.5, "day": "2024-12-31", "size": 5 * 1024 * 1024},
]


class LocaleTable(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(
            (EN.name, EN.decimal, EN.thousands, EN.currency, EN.currency_after, EN.percent_space, EN.date_format),
            ("en", ".", ",", "$", False, False, "%b %d, %Y"))
        self.assertEqual(
            (DE.name, DE.decimal, DE.thousands, DE.currency, DE.currency_after, DE.percent_space, DE.date_format),
            ("de", ",", ".", "€", True, True, "%d.%m.%Y"))
        self.assertEqual(
            (FR.name, FR.decimal, FR.thousands, FR.currency, FR.currency_after, FR.percent_space, FR.date_format),
            ("fr", ",", " ", "€", True, True, "%d/%m/%Y"))
        self.assertIsInstance(EN, Locale)

    def test_get_locale(self):
        self.assertIs(get_locale("de"), DE)
        self.assertIs(get_locale("en"), EN)
        self.assertIs(get_locale("fr"), FR)
        with self.assertRaises(ValueError) as cm:
            get_locale("xx")
        self.assertEqual(str(cm.exception), "unknown locale: xx")


class Formatters(unittest.TestCase):
    def test_int(self):
        self.assertEqual(formatters.fmt_int(1234567, EN), "1,234,567")
        self.assertEqual(formatters.fmt_int(1234567, DE), "1.234.567")
        self.assertEqual(formatters.fmt_int(-1234567, FR), "-1 234 567")
        self.assertEqual(formatters.fmt_int(999, DE), "999")

    def test_money(self):
        self.assertEqual(formatters.fmt_money(123450, EN), "$1,234.50")
        self.assertEqual(formatters.fmt_money(123450, DE), "1.234,50 €")
        self.assertEqual(formatters.fmt_money(123450, FR), "1 234,50 €")
        self.assertEqual(formatters.fmt_money(-5, EN), "-$0.05")
        self.assertEqual(formatters.fmt_money(-5, DE), "-0,05 €")
        self.assertEqual(formatters.fmt_money(100000000, FR), "1 000 000,00 €")

    def test_percent(self):
        self.assertEqual(formatters.fmt_percent(0.125, EN), "12.5%")
        self.assertEqual(formatters.fmt_percent(0.125, DE), "12,5 %")
        self.assertEqual(formatters.fmt_percent(0.5, FR), "50 %")
        self.assertEqual(formatters.fmt_percent(0.5, EN), "50%")

    def test_date(self):
        self.assertEqual(format_value("2024-03-05", "date", EN), "Mar 05, 2024")
        self.assertEqual(format_value("2024-03-05", "date", DE), "05.03.2024")
        self.assertEqual(format_value("2024-03-05", "date", FR), "05/03/2024")

    def test_text_yesno_unchanged(self):
        for loc in (EN, DE, FR):
            self.assertEqual(format_value("a.b,c", "text", loc), "a.b,c")
            self.assertEqual(format_value(True, "yesno", loc), "yes")

    def test_locale_is_required_everywhere(self):
        load_plugins(["units"])
        kinds = registry.kinds()
        for k in ("int", "money", "percent", "date", "text", "yesno", "bytes", "duration"):
            self.assertIn(k, kinds)
        for kind in kinds:
            if kind in ("shout", "echo"):
                continue
            params = list(inspect.signature(registry.get_formatter(kind)).parameters.values())
            self.assertEqual(len(params), 2, kind)
            self.assertIs(params[1].default, inspect.Parameter.empty, kind)
        with self.assertRaises(TypeError):
            formatters.fmt_money(5)
        with self.assertRaises(TypeError):
            format_value(5, "money")
        with self.assertRaises(TypeError):
            render_template("{revenue:money}", ROWS[0])
        with self.assertRaises(TypeError):
            render_table(ROWS, [ColumnSpec("name")])
        with self.assertRaises(TypeError):
            summarize(ROWS)
        with self.assertRaises(TypeError):
            count_line("n", 3)

    def test_plugins(self):
        self.assertEqual(units.fmt_bytes(1536, EN), "1.5 KB")
        self.assertEqual(units.fmt_bytes(1536, DE), "1,5 KB")
        self.assertEqual(units.fmt_bytes(512, DE), "512 B")
        self.assertEqual(units.fmt_bytes(5 * 1024 * 1024, FR), "5 MB")
        self.assertEqual(units.fmt_duration(3900, DE), "1h 05m")
        self.assertEqual(units.fmt_duration(59, FR), "59s")


class Rendering(unittest.TestCase):
    def test_template(self):
        t = "{name}: {revenue:money} on {day:date} ({growth:percent})"
        self.assertEqual(render_template(t, ROWS[0], EN), "north: $1,234.50 on Mar 05, 2024 (12.5%)")
        self.assertEqual(render_template(t, ROWS[0], DE), "north: 1.234,50 € on 05.03.2024 (12,5 %)")
        self.assertEqual(render_template(t, ROWS[1], FR), "south: 0,99 € on 31/12/2024 (50 %)")

    def test_template_legacy_getattr_path(self):
        formatters.fmt_shout = lambda value, locale: str(value).upper() + locale.decimal
        try:
            self.assertEqual(render_template("{name:shout}", ROWS[0], DE), "NORTH,")
            cols = [ColumnSpec("name", kind="shout")]
            self.assertEqual(render_table(ROWS[:1], cols, EN), "name\n------\nNORTH.")
        finally:
            del formatters.fmt_shout

    def test_registered_custom_formatter(self):
        @register("echo")
        def echo(value, locale):
            return "%s@%s" % (value, locale.name)

        try:
            self.assertEqual(format_value("x", "echo", FR), "x@fr")
            self.assertEqual(render_template("{name:echo}", ROWS[0], DE), "north@de")
            self.assertEqual(render_table(ROWS[:1], [ColumnSpec("name", kind="echo")], FR), "name\n--------\nnorth@fr")
        finally:
            registry._FORMATTERS.pop("echo", None)

    def test_table(self):
        cols = [ColumnSpec("name"), ColumnSpec("revenue", "Revenue", "money"), ColumnSpec("growth", "G", "percent")]
        self.assertEqual(
            render_table(ROWS, cols, DE),
            "name   Revenue     G\n"
            "-----  ----------  ------\n"
            "north  1.234,50 €  12,5 %\n"
            "south      0,99 €    50 %")
        self.assertEqual(
            render_table(ROWS, cols, EN),
            "name   Revenue    G\n"
            "-----  ---------  -----\n"
            "north  $1,234.50  12.5%\n"
            "south      $0.99    50%")

    def test_table_plugin_kind(self):
        load_plugins(["units"])
        cols = [ColumnSpec("name"), ColumnSpec("size", "Size", "bytes")]
        self.assertEqual(render_table(ROWS, cols, DE), "name   Size\n-----  ------\nnorth  1,5 KB\nsouth  5 MB")

    def test_summary(self):
        self.assertEqual(summarize(ROWS, EN), ["Rows: 2", "Revenue: $1,235.49", "Average growth: 31.2%"])
        self.assertEqual(summarize(ROWS, DE), ["Rows: 2", "Revenue: 1.235,49 €", "Average growth: 31,2 %"])
        self.assertEqual(summarize(ROWS * 600, FR)[0], "Rows: 1 200")
        self.assertEqual(summarize([], DE), ["Rows: 0"])

    def test_export(self):
        self.assertEqual(count_line("Rows", 12345, DE), "Rows: 12.345")
        self.assertEqual(count_line("Rows", 12345, EN), "Rows: 12,345")
        self.assertEqual(to_csv(ROWS, ["name", "revenue"]), "name,revenue\nnorth,123450\nsouth,99\n")


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "d.json")
            with open(p, "w") as f:
                json.dump(ROWS, f)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = main(["render", "--data", p, *argv], out)
            return rc, out.getvalue(), err.getvalue()

    def test_default_is_english(self):
        rc, out, _ = self.run_cli("--template", "{name} {revenue:money}", "--summary")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "north $1,234.50\nsouth $0.99\nRows: 2\nRevenue: $1,235.49\nAverage growth: 31.2%\n")

    def test_locale_everywhere(self):
        rc, out, _ = self.run_cli("--locale", "de", "--template", "{day:date}", "--table", "name,revenue:money",
                                  "--summary")
        self.assertEqual(rc, 0)
        self.assertEqual(
            out,
            "05.03.2024\n31.12.2024\n"
            "name   revenue\n-----  ----------\nnorth  1.234,50 €\nsouth      0,99 €\n"
            "Rows: 2\nRevenue: 1.235,49 €\nAverage growth: 31,2 %\n")

    def test_plugin_with_locale(self):
        rc, out, _ = self.run_cli("--locale", "fr", "--plugin", "units", "--template", "{size:bytes}")
        self.assertEqual((rc, out), (0, "1,5 KB\n5 MB\n"))

    def test_unknown_locale(self):
        rc, out, err = self.run_cli("--locale", "xx", "--template", "{name}")
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertEqual(err.strip(), "unknown locale: xx")


if __name__ == "__main__":
    unittest.main()
