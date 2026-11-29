"""Built-in formatters. Every public formatter is named fmt_<kind> and registered as <kind>.

Output is currently hard-wired to English conventions.
"""
import datetime

from reportkit.registry import register


def _group(digits, sep=","):
    out = []
    while len(digits) > 3:
        out.append(digits[-3:])
        digits = digits[:-3]
    out.append(digits)
    return sep.join(reversed(out))


@register("int")
def fmt_int(value):
    n = int(value)
    sign = "-" if n < 0 else ""
    return sign + _group(str(abs(n)))


@register("money")
def fmt_money(value):
    """value is an integer number of cents."""
    cents = int(value)
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return "%s$%s.%02d" % (sign, _group(str(cents // 100)), cents % 100)


@register("percent")
def fmt_percent(value):
    """value is a fraction: 0.125 -> 12.5%; one decimal, trailing .0 dropped."""
    text = "%.1f" % (float(value) * 100)
    if text.endswith(".0"):
        text = text[:-2]
    return text + "%"


@register("date")
def fmt_date(value):
    if isinstance(value, str):
        value = datetime.date.fromisoformat(value)
    return value.strftime("%b %d, %Y")


@register("text")
def fmt_text(value):
    return str(value)


@register("yesno")
def fmt_yesno(value):
    return "yes" if value else "no"
