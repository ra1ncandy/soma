"""Build an Invoice from its JSON form."""
import json

from .models import Invoice, Line


def load_invoice(data):
    lines = []
    for d in data["lines"]:
        lines.append(Line(d["description"], int(d["quantity"]), int(d["unit_price"]), d.get("tax_code", "ZERO")))
    return Invoice(data["number"], data["currency"], int(data["issued_at"]), lines)


def load_file(path):
    with open(path) as f:
        return load_invoice(json.load(f))
