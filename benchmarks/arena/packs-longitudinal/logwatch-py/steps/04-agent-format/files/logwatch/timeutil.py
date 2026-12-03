"""Time helpers.

Every timestamp inside logwatch is an int of UTC epoch seconds. The one exception is the legacy
lwagent collector, which writes milliseconds: convert those at the edge with from_millis. Never
use local time (time.mktime, naive datetime.timestamp()).
"""
import calendar
import re
import time

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$")


def offset_seconds(zone):
    """Seconds east of UTC for 'Z', '+0200' or '-05:30' (None counts as UTC)."""
    if not zone or zone == "Z":
        return 0
    sign = -1 if zone[0] == "-" else 1
    digits = zone[1:].replace(":", "")
    return sign * (int(digits[:2]) * 3600 + int(digits[2:]) * 60)


def parse_ts(text):
    """Epoch seconds from digits or ISO-8601 ('Z', an offset, or none meaning UTC)."""
    text = text.strip()
    if text.isdigit():
        return int(text)
    m = _ISO.match(text)
    if not m:
        raise ValueError("bad timestamp: %r" % text)
    y, mo, d, h, mi, s = (int(x) for x in m.groups()[:6])
    return calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0)) - offset_seconds(m.group(7))


def format_ts(ts):
    """ISO-8601 text in UTC: 1760000000 -> '2025-10-09T08:53:20Z'."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def bucket_start(ts, size):
    """Start of the window of `size` seconds that holds ts. Windows are [start, start + size)."""
    if size <= 0:
        raise ValueError("window size must be positive")
    return ts - ts % size


def from_millis(ms):
    """Whole seconds (rounded down) from epoch milliseconds."""
    return ms // 1000
