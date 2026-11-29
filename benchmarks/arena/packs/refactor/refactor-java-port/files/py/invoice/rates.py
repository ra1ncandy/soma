"""Percentages."""
import re
from decimal import Decimal

from invoice.money import plain

_PERCENT = re.compile(r"(\d+(\.\d+)?)%")


def parse_percent(text):
    """'19%' -> Decimal('0.19'); '7.5%' -> Decimal('0.075'). Any other text is an error."""
    m = _PERCENT.fullmatch(text.strip())
    if not m:
        raise ValueError("bad percent %r" % text)
    return Decimal(m.group(1)) / 100


def format_percent(rate):
    """Decimal('0.075') -> '7.5%'; Decimal('0.19') -> '19%'; Decimal('1') -> '100%'."""
    return plain(rate * 100) + "%"
