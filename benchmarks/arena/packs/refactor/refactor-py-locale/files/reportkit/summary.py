"""One-line-per-metric summaries of a list of rows."""
from reportkit.formatters import fmt_int, fmt_money, fmt_percent

METRICS = [
    ("Rows", lambda rows: fmt_int(len(rows))),
    ("Revenue", lambda rows: fmt_money(sum(r["revenue"] for r in rows))),
    ("Average growth", lambda rows: fmt_percent(sum(r["growth"] for r in rows) / len(rows))),
]


def summarize(rows):
    if not rows:
        return ["Rows: 0"]
    return ["%s: %s" % (label, compute(rows)) for label, compute in METRICS]
