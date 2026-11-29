"""Timing and durations."""
import re
import time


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
