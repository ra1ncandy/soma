"""Money amounts. Everything is a Decimal; rounding is always half-even (banker's rounding)."""
import re
from decimal import ROUND_HALF_EVEN, Decimal

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
DECIMALS = {"JPY": 0}  # every other currency has two decimal places

_AMOUNT = re.compile(r"-?(\d+(\.\d*)?|\.\d+)")


def places(currency):
    return DECIMALS.get(currency, 2)


def parse_amount(text):
    """'1,234.50' -> Decimal('1234.50'). Commas are dropped wherever they are; '-' only in front."""
    t = text.strip().replace(",", "")
    if not _AMOUNT.fullmatch(t):
        raise ValueError("bad amount %r" % text)
    return Decimal(t)


def quantize(d, currency):
    return d.quantize(Decimal(1).scaleb(-places(currency)), rounding=ROUND_HALF_EVEN)


def plain(d):
    """Decimal without exponent or trailing zeros: 3.50 -> '3.5', 100 -> '100', 0.00 -> '0'."""
    return format(d.normalize(), "f")


def _group(digits):
    out = []
    while len(digits) > 3:
        out.append(digits[-3:])
        digits = digits[:-3]
    out.append(digits)
    return ",".join(reversed(out))


def format_money(d, currency):
    """-1234.5 EUR -> '-€1,234.50'; unknown currency codes are written 'XYZ 1,234.50'."""
    q = quantize(d, currency)
    sign = "-" if q < 0 else ""
    text = format(abs(q), "f")
    whole, _, frac = text.partition(".")
    symbol = SYMBOLS.get(currency)
    prefix = symbol if symbol is not None else currency + " "
    return sign + prefix + _group(whole) + ("." + frac if frac else "")


def to_minor(d, currency):
    """Integer count of the smallest currency unit (cents), after rounding."""
    return int(quantize(d, currency).scaleb(places(currency)))


def from_minor(n, currency):
    return Decimal(n).scaleb(-places(currency))
