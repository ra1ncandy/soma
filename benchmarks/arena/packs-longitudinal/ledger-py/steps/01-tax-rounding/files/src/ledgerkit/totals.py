"""Invoice arithmetic. All results are integers in minor units."""


def subtotal(inv):
    return sum(line.amount for line in inv.lines)


def tax_breakdown(inv):
    """Tax per rate in basis points: {rate_bp: tax}."""
    out = {}
    for line in inv.lines:
        out[line.rate_bp] = out.get(line.rate_bp, 0) + line.amount * line.rate_bp // 10000
    return out


def tax_total(inv):
    return sum(tax_breakdown(inv).values())


def total(inv):
    return subtotal(inv) + tax_total(inv)
