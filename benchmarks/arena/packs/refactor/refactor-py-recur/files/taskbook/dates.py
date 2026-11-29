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
