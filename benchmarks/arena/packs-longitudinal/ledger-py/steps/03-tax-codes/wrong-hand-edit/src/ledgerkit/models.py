"""Plain data classes. Money fields are integers in minor units."""
from dataclasses import dataclass, field

from . import tax


@dataclass(frozen=True)
class Line:
    description: str
    quantity: int
    unit_price: int
    tax_code: str = "ZERO"  # a code from data/tax_rates.csv

    def __post_init__(self):
        tax.lookup(self.tax_code)  # raises UnknownTaxCode

    @property
    def rate_bp(self):
        """Tax rate in basis points (1900 = 19%), from the rates table."""
        return tax.lookup(self.tax_code)

    @property
    def amount(self):
        return self.quantity * self.unit_price


@dataclass
class Invoice:
    number: str
    currency: str
    issued_at: int  # UTC epoch seconds
    lines: list = field(default_factory=list)
