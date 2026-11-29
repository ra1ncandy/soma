"""Helpers for sequences and mappings."""


def chunked(items, size):
    """Yield lists of at most size items."""
    if size < 1:
        raise ValueError("size must be positive")
    buf = []
    for item in items:
        buf.append(item)
        if len(buf) == size:
            yield buf
            buf = []
    if buf:
        yield buf


def flatten(nested):
    """Flatten arbitrarily nested lists and tuples (not strings, not dicts) into one list."""
    out = []
    for item in nested:
        if isinstance(item, (list, tuple)):
            out.extend(flatten(item))
        else:
            out.append(item)
    return out


def group_by(items, key):
    """Group items into a dict of lists keyed by key(item), preserving item order."""
    out = {}
    for item in items:
        out.setdefault(key(item), []).append(item)
    return out


def unique(items, key=None):
    """Drop duplicates, keeping the first of each; key() says what counts as the same."""
    seen, out = set(), []
    for item in items:
        k = item if key is None else key(item)
        if k not in seen:
            seen.add(k)
            out.append(item)
    return out


def deep_merge(base, override):
    """New dict: override wins, nested dicts merge recursively, inputs are not mutated."""
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out
