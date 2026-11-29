"""Country lookup for IP prefixes; the table is tiny but the real one is a network call."""
from svc.cache import cached

TABLE = {"10.": "private", "192.168.": "private", "8.8.": "US", "1.1.": "AU"}
CALLS = []


@cached(max_size=2)
def country_of(prefix):
    CALLS.append(prefix)
    return TABLE.get(prefix, "unknown")
