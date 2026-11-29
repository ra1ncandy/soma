"""Date helpers. Dates are written YYYY-MM-DD everywhere."""
import datetime
import re

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(text):
    if not _ISO.match(text):
        raise ValueError("bad date: %s" % text)
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise ValueError("bad date: %s" % text) from None


def format_date(d):
    return d.isoformat()


def add_days(d, n):
    return d + datetime.timedelta(days=n)


def interval_days(repeat):
    """'3d' -> 3, '2w' -> 14."""
    n = int(repeat[:-1])
    return n * 7 if repeat[-1] == "w" else n


def next_due(due, repeat, today):
    """The first due + k*interval (k >= 1) that is not before today."""
    step = interval_days(repeat)
    nxt = add_days(due, step)
    while nxt < today:
        nxt = add_days(nxt, step)
    return nxt
