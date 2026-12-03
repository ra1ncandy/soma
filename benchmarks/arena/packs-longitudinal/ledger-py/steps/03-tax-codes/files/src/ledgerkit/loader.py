"""Build an Invoice from its JSON form."""
import json

from . import tax
from .models import Invoice, Line


def load_invoice(data):
    lines = []
    for d in data["lines"]:
        code = d.get("tax_code")
        rate = tax.lookup(code) if code else 0
        lines.append(Line(d["description"], int(d["quantity"]), int(d["unit_price"]), rate))
    return Invoice(data["number"], data["currency"], int(data["issued_at"]), lines)


def load_file(path):
    with open(path) as f:
        return load_invoice(json.load(f))
