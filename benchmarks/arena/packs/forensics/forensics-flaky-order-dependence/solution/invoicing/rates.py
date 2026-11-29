"""Tax tables, loaded once per region."""

LOADS = 0  # how many times a table was actually built (observability for the cache)

_SOURCE = {
    "US": [("CA", 725), ("NY", 400), ("TX", 625)],
    "EU": [("DE", 1900), ("FR", 2000), ("NL", 2100)],
}
_CACHE = {}


def tax_table(region):
    """Rows of {"code", "bp"} (basis points) in the order of the source table."""
    global LOADS
    if region not in _CACHE:
        LOADS += 1
        _CACHE[region] = [{"code": c, "bp": b} for c, b in _SOURCE[region]]
    return [dict(r) for r in _CACHE[region]]


def top_rate(region):
    """The row with the highest rate in the region."""
    rows = tax_table(region)
    rows.sort(key=lambda r: -r["bp"])
    return rows[0]
