"""Dates, payment terms and business days."""
import calendar
import datetime
import re

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_date(text):
    t = text.strip()
    if not _ISO.fullmatch(t):
        raise ValueError("bad date %r" % text)
    try:
        return datetime.date.fromisoformat(t)
    except ValueError:
        raise ValueError("bad date %r" % text) from None


def format_date(d):
    return "%s (%s)" % (d.isoformat(), WEEKDAYS[d.weekday()])


def add_days(d, n):
    return d + datetime.timedelta(days=n)


def add_months(d, n):
    """Same day number n months later, clamped to the length of that month (Jan 31 + 1 -> Feb 28/29)."""
    year, month0 = divmod(d.year * 12 + d.month - 1 + n, 12)
    month = month0 + 1
    return datetime.date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def end_of_month(d):
    return datetime.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def parse_terms(text):
    """'net 30' (days), 'net 2m' (months), 'eom', 'eom+15', 'immediate'. Case and spacing are free.

    Returns (kind, n, unit): kind 'net' or 'eom'; unit 'd' or 'm'.
    """
    t = " ".join(text.lower().split())
    m = re.fullmatch(r"net (\d+)([dm]?)", t)
    if m:
        n, unit = int(m.group(1)), m.group(2) or "d"
        kind = "net"
    elif t == "immediate":
        n, unit, kind = 0, "d", "net"
    elif t == "eom":
        n, unit, kind = 0, "d", "eom"
    else:
        m = re.fullmatch(r"eom ?\+ ?(\d+)", t)
        if not m:
            raise ValueError("bad terms %r" % text)
        n, unit, kind = int(m.group(1)), "d", "eom"
    if n > 365:
        raise ValueError("terms too long %r" % text)
    return kind, n, unit


def base_due(invoice_date, terms):
    kind, n, unit = terms
    if kind == "eom":
        return add_days(end_of_month(invoice_date), n)
    return add_months(invoice_date, n) if unit == "m" else add_days(invoice_date, n)


def next_business_day(d):
    """Saturday and Sunday move to the following Monday."""
    wd = d.weekday()
    return add_days(d, 7 - wd) if wd >= 5 else d
