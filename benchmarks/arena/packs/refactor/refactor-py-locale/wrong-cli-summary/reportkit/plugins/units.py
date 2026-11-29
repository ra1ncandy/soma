"""Formatters for sizes and durations."""
from reportkit.registry import register

_UNITS = ["B", "KB", "MB", "GB", "TB"]


@register("bytes")
def fmt_bytes(value, locale):
    size = float(value)
    unit = 0
    while size >= 1024 and unit < len(_UNITS) - 1:
        size /= 1024
        unit += 1
    if unit == 0:
        return "%d B" % int(size)
    text = "%.1f" % size
    if text.endswith(".0"):
        text = text[:-2]
    return "%s %s" % (text.replace(".", locale.decimal), _UNITS[unit])


@register("duration")
def fmt_duration(value, locale):
    """value is seconds: 3900 -> '1h 05m', 59 -> '59s'."""
    s = int(value)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return "%dh %02dm" % (h, m)
    if m:
        return "%dm %02ds" % (m, sec)
    return "%ds" % sec
