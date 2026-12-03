"""Export an invoice in one of several formats."""
import csv
import html as _html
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


def to_html(inv):
    def fmt(amount):
        return money.format_minor(amount, inv.currency)

    esc = _html.escape
    out = [
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8"><title>Invoice %s</title></head><body>' % esc(inv.number),
        "<h1>Invoice %s</h1>" % esc(inv.number),
        '<table class="lines">',
    ]
    for l in inv.lines:
        out.append("<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            esc(l.description), l.quantity, fmt(l.unit_price), esc(l.tax_code), fmt(l.amount)))
    out.append("</table>")
    out.append('<table class="totals">')
    out.append("<tr><th>Subtotal</th><td>%s</td></tr>" % fmt(totals.subtotal(inv)))
    for bp, tax in sorted(totals.tax_breakdown(inv).items()):
        if bp:
            out.append("<tr><th>Tax %s</th><td>%s</td></tr>" % (money.format_bp(bp), fmt(tax)))
    out.append("<tr><th>Total</th><td>%s</td></tr>" % fmt(totals.total(inv)))
    out.append("</table>")
    out.append("</body></html>")
    return "\n".join(out) + "\n"


EXPORTERS = {
    "csv": to_csv,
    "html": to_html,
    "json": to_json,
    "txt": to_txt,
}


def export_all(inv, formats=None):
    """{format: text}. formats defaults to config.ENABLED_FORMATS."""
    names = config.ENABLED_FORMATS if formats is None else formats
    return {name: EXPORTERS[name](inv) for name in names}
