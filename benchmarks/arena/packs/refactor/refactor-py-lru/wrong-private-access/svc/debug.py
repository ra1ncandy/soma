"""Debug helpers."""


def dump(cache):
    """Lines 'key=value' for every stored entry, sorted by key text; expired entries are skipped."""
    return ["%s=%r" % (k, v) for k, (v, exp) in sorted(cache._data.items(), key=lambda kv: str(kv[0]))
            if exp is None or cache._clock() < exp]
