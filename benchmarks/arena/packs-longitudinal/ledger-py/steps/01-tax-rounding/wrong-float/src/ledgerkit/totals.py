"""Invoice arithmetic. All results are integers in minor units."""
from .money import round_div


def subtotal(inv):
    return sum(line.amount for line in inv.lines)


def tax_breakdown(inv):
    """Tax per rate in basis points: {rate_bp: tax}.

    The lines of one rate are summed first and the tax on that sum is rounded once.
    """
    base = {}
    for line in inv.lines:
        base[line.rate_bp] = base.get(line.rate_bp, 0) + line.amount
    return {bp: int(round(amount * bp / 10000)) for bp, amount in base.items()}


def tax_total(inv):
    return sum(tax_breakdown(inv).values())


def total(inv):
    return subtotal(inv) + tax_total(inv)
