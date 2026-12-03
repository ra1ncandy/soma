"""Export an invoice in one of several formats."""
import csv
import io
import json

from . import config, money, render, totals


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
                "tax_code": l.tax_code,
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


def to_csv(inv):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["number", "description", "quantity", "unit_price", "line_total"])
    for l in inv.lines:
        writer.writerow([
            inv.number,
            l.description,
            l.quantity,
            money.format_minor(l.unit_price, inv.currency),
            money.format_minor(l.amount, inv.currency),
        ])
    return buf.getvalue()


EXPORTERS = {
    "csv": to_csv,
    "json": to_json,
    "txt": to_txt,
}


def export_all(inv, formats=None):
    """{format: text}. formats defaults to config.ENABLED_FORMATS."""
    names = config.ENABLED_FORMATS if formats is None else formats
    return {name: EXPORTERS[name](inv) for name in names}
