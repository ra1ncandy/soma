"""One-line-per-metric summaries of a list of rows."""
from reportkit.formatters import fmt_int, fmt_money, fmt_percent

METRICS = [
    ("Rows", lambda rows, loc: fmt_int(len(rows), loc)),
    ("Revenue", lambda rows, loc: fmt_money(sum(r["revenue"] for r in rows), loc)),
    ("Average growth", lambda rows, loc: fmt_percent(sum(r["growth"] for r in rows) / len(rows), loc)),
]


def summarize(rows, locale):
    if not rows:
        return ["Rows: 0"]
    return ["%s: %s" % (label, compute(rows, locale)) for label, compute in METRICS]
