"""Tax rate lookup by code (see rates.py, generated from data/tax_rates.csv)."""
from . import rates


class UnknownTaxCode(ValueError):
    pass


def lookup(code):
    """Rate in basis points for a tax code such as 'DE-STD'."""
    try:
        return rates.RATES[code]
    except KeyError:
        raise UnknownTaxCode(code) from None
