"""Plain exports. Counts are formatted for people, raw values are not."""
from reportkit import formatters


def count_line(label, n, locale):
    return "%s: %s" % (label, formatters.fmt_int(n, locale))


def to_csv(rows, fields):
    lines = [",".join(fields)]
    for r in rows:
        lines.append(",".join(str(r[f]) for f in fields))
    return "\n".join(lines) + "\n"
