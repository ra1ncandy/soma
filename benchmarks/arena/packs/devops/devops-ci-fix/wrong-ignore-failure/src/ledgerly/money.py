"""Money helpers: amounts are integer cents."""
from decimal import Decimal


def parse_amount(text):
    """Parse '1,234.50' into 123450 cents."""
    return int(Decimal(text.replace(",", "")) * 100)


def format_cents(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return "%s%s.%02d" % (sign, format(cents // 100, ","), cents % 100)
