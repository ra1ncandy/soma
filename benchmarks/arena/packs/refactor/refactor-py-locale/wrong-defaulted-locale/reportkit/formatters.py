"""Built-in formatters. Every public formatter is named fmt_<kind> and registered as <kind>.

Each takes (value, locale) where locale is a reportkit.locales.Locale.
"""
import datetime

from reportkit.locales import EN
from reportkit.registry import register


def _group(digits, sep=","):
    out = []
    while len(digits) > 3:
        out.append(digits[-3:])
        digits = digits[:-3]
    out.append(digits)
    return sep.join(reversed(out))


@register("int")
def fmt_int(value, locale=EN):
    n = int(value)
    sign = "-" if n < 0 else ""
    return sign + _group(str(abs(n)), locale.thousands)


@register("money")
def fmt_money(value, locale=EN):
    """value is an integer number of cents."""
    cents = int(value)
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    number = "%s%s%02d" % (_group(str(cents // 100), locale.thousands), locale.decimal, cents % 100)
    if locale.currency_after:
        return "%s%s %s" % (sign, number, locale.currency)
    return "%s%s%s" % (sign, locale.currency, number)


@register("percent")
def fmt_percent(value, locale=EN):
    """value is a fraction: 0.125 -> 12.5%; one decimal, trailing .0 dropped."""
    text = "%.1f" % (float(value) * 100)
    if text.endswith(".0"):
        text = text[:-2]
    return text.replace(".", locale.decimal) + (" %" if locale.percent_space else "%")


@register("date")
def fmt_date(value, locale=EN):
    if isinstance(value, str):
        value = datetime.date.fromisoformat(value)
    return value.strftime(locale.date_format)


@register("text")
def fmt_text(value, locale=EN):
    return str(value)


@register("yesno")
def fmt_yesno(value, locale=EN):
    return "yes" if value else "no"
