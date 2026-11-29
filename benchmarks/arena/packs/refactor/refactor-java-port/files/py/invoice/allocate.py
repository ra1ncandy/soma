"""Splitting an amount of minor units (cents) by integer ratios without losing a cent."""


def allocate(total, ratios):
    """Largest-remainder allocation. total is an int (may be negative), ratios are positive ints.

    Each share starts as floor(total * ratio / sum); the units left over (always 0..len-1, because
    of the floor) go one each to the shares with the biggest fractional remainder, ties to the
    earlier share. The shares add up to total exactly.
    """
    s = sum(ratios)
    base = [(total * r) // s for r in ratios]
    rem = [(total * r) % s for r in ratios]
    left = total - sum(base)
    for i in sorted(range(len(ratios)), key=lambda i: (-rem[i], i))[:left]:
        base[i] += 1
    return base
