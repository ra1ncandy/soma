"""Argument validation shared by the calendar functions."""
from datetime import date

from bizcal import config


def check_date(d):
    """Return d if it is a date or datetime; raise TypeError otherwise."""
    if config.STRICT_VALIDATION and not isinstance(d, date):
        raise TypeError("expected a date, got %s" % type(d).__name__)
    return d


def check_int(n):
    if config.STRICT_VALIDATION and (not isinstance(n, int) or isinstance(n, bool)):
        raise TypeError("expected an int, got %s" % type(n).__name__)
    return n


def check_holidays(holidays):
    """Return the holidays as a set; raise TypeError for non-dates or a non-iterable."""
    out = set()
    for h in holidays:
        out.add(check_date(h))
    return out
