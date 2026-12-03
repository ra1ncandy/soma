"""Plain data classes. Money fields are integers in minor units."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Line:
    description: str
    quantity: int
    unit_price: int
    rate_bp: int = 0  # tax rate in basis points (1900 = 19%)

    @property
    def amount(self):
        return self.quantity * self.unit_price


@dataclass
class Invoice:
    number: str
    currency: str
    issued_at: int  # UTC epoch seconds
    lines: list = field(default_factory=list)
