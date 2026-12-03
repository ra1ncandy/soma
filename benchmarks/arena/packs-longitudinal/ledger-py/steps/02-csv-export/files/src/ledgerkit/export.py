"""Export an invoice in one of several formats."""
import json

from . import config, render, totals


def to_json(inv):
    data = {
        "number": inv.number,
        "currency": inv.currency,
        "issued_at": inv.issued_at,
        "lines": [
            {
                "description": l.description,
                "quantity": l.quantity,
                "unit_price": l.unit_price,
                "rate_bp": l.rate_bp,
                "amount": l.amount,
            }
            for l in inv.lines
        ],
        "subtotal": totals.subtotal(inv),
        "tax": {str(bp): t for bp, t in sorted(totals.tax_breakdown(inv).items())},
        "tax_total": totals.tax_total(inv),
        "total": totals.total(inv),
    }
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def to_txt(inv):
    return render.render_text(inv)


EXPORTERS = {
    "json": to_json,
    "txt": to_txt,
}


def export_all(inv, formats=None):
    """{format: text}. formats defaults to config.ENABLED_FORMATS."""
    names = config.ENABLED_FORMATS if formats is None else formats
    return {name: EXPORTERS[name](inv) for name in names}
