"""Plain-text rendering of an invoice."""
import time

from . import money, totals


def render_text(inv):
    def fmt(amount):
        return money.format_minor(amount, inv.currency)

    day = time.strftime("%Y-%m-%d", time.gmtime(inv.issued_at))
    out = ["Invoice %s  %s" % (inv.number, day)]
    for line in inv.lines:
        out.append("  %-24s %3d x %10s = %10s" % (line.description, line.quantity, fmt(line.unit_price), fmt(line.amount)))
    out.append("Subtotal: %s %s" % (fmt(totals.subtotal(inv)), inv.currency))
    for bp, tax in sorted(totals.tax_breakdown(inv).items()):
        if bp:
            out.append("Tax %s: %s %s" % (money.format_bp(bp), fmt(tax), inv.currency))
    out.append("Total: %s %s" % (fmt(totals.total(inv)), inv.currency))
    return "\n".join(out) + "\n"
