"""Everything small and reusable that opskit needs, in one place."""
import os
import re
import time
import unicodedata

__all__ = [
    "slugify", "truncate", "snake_case", "pluralize",
    "normalize_path", "safe_join", "ensure_dir", "PathEscape",
    "Timer", "human_duration", "parse_duration",
    "chunked", "flatten", "group_by", "unique", "deep_merge",
    "retry", "RetryError", "backoff_delays",
]

# ---------------------------------------------------------------- strings

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
_CAMEL_1 = re.compile(r"(.)([A-Z][a-z]+)")
_CAMEL_2 = re.compile(r"([a-z0-9])([A-Z])")


def slugify(text, sep="-"):
    """'Héllo, Wörld!' -> 'hello-world'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return _SLUG_STRIP.sub(sep, text.lower()).strip(sep)


def truncate(text, width, ellipsis="..."):
    """Shorten text to at most width characters, ending in the ellipsis when it was cut."""
    if width < len(ellipsis):
        raise ValueError("width smaller than the ellipsis")
    if len(text) <= width:
        return text
    return text[: width - len(ellipsis)] + ellipsis


def snake_case(name):
    """'HTTPServerError' -> 'http_server_error'; 'fooBar-baz qux' -> 'foo_bar_baz_qux'."""
    name = re.sub(r"[\s\-]+", "_", name.strip())
    name = _CAMEL_1.sub(r"\1_\2", name)
    return _CAMEL_2.sub(r"\1_\2", name).lower()


def pluralize(count, word, plural=None):
    """pluralize(1, 'job') -> '1 job'; pluralize(3, 'job') -> '3 jobs'; pluralize(2, 'box', 'boxes')."""
    if count == 1:
        return "%d %s" % (count, word)
    return "%d %s" % (count, plural or word + "s")


# ------------------------------------------------------------------ paths


class PathEscape(ValueError):
    """A joined path would leave its base directory."""


def normalize_path(path):
    """Collapse '.', '..' and doubled slashes without touching the filesystem; '' becomes '.'."""
    return os.path.normpath(path) if path else "."


def safe_join(base, *parts):
    """Join parts under base; raise PathEscape if the result is outside base."""
    base = os.path.abspath(base)
    joined = os.path.abspath(os.path.join(base, *parts))
    if joined != base and not joined.startswith(base + os.sep):
        raise PathEscape("%r escapes %r" % (os.path.join(*parts), base))
    return joined


def ensure_dir(path):
    """Create the directory (and parents) if needed and return it."""
    os.makedirs(path, exist_ok=True)
    return path


# ------------------------------------------------------------------- time


class Timer:
    """Context manager measuring wall time with time.monotonic."""

    def __init__(self):
        self.start = None
        self.elapsed = None

    def __enter__(self):
        self.start = time.monotonic()
        return self

    def __exit__(self, *exc):
        self.elapsed = time.monotonic() - self.start
        return False


_UNITS = [("d", 86400), ("h", 3600), ("m", 60), ("s", 1)]


def human_duration(seconds):
    """3725 -> '1h 2m 5s'; 0 -> '0s'; fractional seconds are dropped."""
    seconds = int(seconds)
    if seconds <= 0:
        return "0s"
    out = []
    for suffix, size in _UNITS:
        n, seconds = divmod(seconds, size)
        if n:
            out.append("%d%s" % (n, suffix))
    return " ".join(out)


_DURATION = re.compile(r"(\d+)\s*([dhms])")


def parse_duration(text):
    """'1h30m' -> 5400. Raises ValueError unless the whole text is made of <n><d|h|m|s> groups."""
    text = text.strip().lower()
    pos, total = 0, 0
    sizes = dict(_UNITS)
    while pos < len(text):
        m = _DURATION.match(text, pos)
        if not m:
            raise ValueError("bad duration: %r" % text)
        total += int(m.group(1)) * sizes[m.group(2)]
        pos = m.end()
        while pos < len(text) and text[pos] == " ":
            pos += 1
    if pos == 0:
        raise ValueError("bad duration: %r" % text)
    return total


# ------------------------------------------------------------ collections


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


# ------------------------------------------------------------------ retry


class RetryError(Exception):
    """All attempts failed; __cause__ is the last error."""

    def __init__(self, attempts):
        super().__init__("failed after %d attempts" % attempts)
        self.attempts = attempts


def backoff_delays(attempts, base=0.5, factor=2.0, cap=30.0):
    """The sleeps between attempts: base, base*factor, ... each capped; attempts-1 of them."""
    return [min(cap, base * factor ** i) for i in range(max(attempts - 1, 0))]


def retry(fn, attempts=3, base=0.5, exceptions=(Exception,)):
    """Call fn() until it returns; sleep between failures (time.sleep); RetryError at the end."""
    delays = backoff_delays(attempts, base)
    last = None
    for i in range(attempts):
        try:
            return fn()
        except exceptions as e:
            last = e
            if i < len(delays):
                time.sleep(delays[i])
    raise RetryError(attempts) from last
