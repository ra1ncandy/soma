"""Fixed-width text tables."""
from reportkit import formatters
from reportkit.registry import get_formatter


class ColumnSpec:
    def __init__(self, field, title=None, kind="text", align=None):
        self.field = field
        self.title = title or field
        self.kind = kind
        self.align = align or ("right" if kind in ("int", "money", "percent") else "left")

    def formatter(self):
        fn = getattr(formatters, "fmt_" + self.kind, None)
        if fn is None:
            fn = get_formatter(self.kind)
        return fn

    def render(self, row, locale):
        return self.formatter()(row[self.field], locale)


def _pad(text, width, align):
    return text.rjust(width) if align == "right" else text.ljust(width)


def render_table(rows, columns, locale):
    cells = [[c.render(r, locale) for c in columns] for r in rows]
    widths = [len(c.title) for c in columns]
    for line in cells:
        for i, text in enumerate(line):
            widths[i] = max(widths[i], len(text))
    out = ["  ".join(_pad(c.title, widths[i], "left") for i, c in enumerate(columns)).rstrip()]
    out.append("  ".join("-" * w for w in widths))
    for line in cells:
        out.append("  ".join(_pad(t, widths[i], columns[i].align) for i, t in enumerate(line)).rstrip())
    return "\n".join(out)
