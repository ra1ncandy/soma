"""Debug helpers."""


def dump(cache):
    """Lines 'key=value' for every live entry, sorted by key text; does not disturb the cache."""
    return ["%s=%r" % (k, cache.peek(k)) for k in sorted(cache.keys(), key=str)]
