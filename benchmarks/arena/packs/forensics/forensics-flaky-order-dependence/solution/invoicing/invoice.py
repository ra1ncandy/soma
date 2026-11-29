"""Invoice assembly."""
from .client import get_client
from .format import Formatter
from .rates import tax_table


def build_invoice(lines, region, state, formatter=None, client=None):
    """lines: [(qty, unit_cents)]. Tax is rounded half up to the cent."""
    formatter = formatter or Formatter()
    client = client or get_client()
    sub = sum(q * c for q, c in lines)
    bp = next(r["bp"] for r in tax_table(region) if r["code"] == state)
    tax = (sub * bp + 5000) // 10000
    return {
        "subtotal": formatter.money(sub),
        "tax": formatter.money(tax),
        "total": formatter.money(sub + tax),
        "post_to": client.url("invoices"),
    }
