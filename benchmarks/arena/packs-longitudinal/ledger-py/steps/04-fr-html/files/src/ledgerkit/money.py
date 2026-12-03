"""Money helpers.

Amounts are integers in the currency's minor unit (cents, yen, fils). Never use floats for
money. Rounding happens only through round_div, which rounds half to even.
"""

EXPONENT = {"EUR": 2, "USD": 2, "GBP": 2, "RON": 2, "JPY": 0, "KWD": 3}


def exponent(currency):
    try:
        return EXPONENT[currency]
    except KeyError:
        raise ValueError("unknown currency: %r" % (currency,)) from None


def round_div(n, d):
    """n / d as an integer; an exact tie goes to the even neighbour (banker's rounding). d > 0."""
    if d <= 0:
        raise ValueError("divisor must be positive")
    q, r = divmod(n, d)
    if 2 * r > d or (2 * r == d and q % 2 == 1):
        q += 1
    return q


def format_minor(amount, currency):
    """Decimal text of a minor-unit amount: 1250 EUR -> '12.50', 1250 JPY -> '1250'."""
    exp = exponent(currency)
    sign = "-" if amount < 0 else ""
    whole, frac = divmod(abs(amount), 10 ** exp)
    if exp == 0:
        return "%s%d" % (sign, whole)
    return "%s%d.%0*d" % (sign, whole, exp, frac)


def format_bp(bp):
    """A rate in basis points as text: 1900 -> '19%', 550 -> '5.5%'."""
    whole, frac = divmod(bp, 100)
    text = "%d" % whole if frac == 0 else ("%d.%02d" % (whole, frac)).rstrip("0")
    return text + "%"
