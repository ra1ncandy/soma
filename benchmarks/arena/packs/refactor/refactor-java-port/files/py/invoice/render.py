"""Computing and printing invoices."""
from decimal import Decimal

from invoice import dates, money, rates
from invoice.allocate import allocate


def compute(inv):
    """Per line: net = quantize(qty * unit * (1 - discount)), tax = quantize(net * rate).

    Totals are sums of the rounded per-line figures (so they always match the printed lines).
    """
    cur = inv.currency
    nets, taxes = [], []
    for item in inv.lines:
        net = money.quantize(item.qty * item.unit * (1 - item.discount), cur)
        nets.append(net)
        taxes.append(money.quantize(net * item.tax_rate, cur))
    by_rate = {}
    for item, tax in zip(inv.lines, taxes):
        by_rate[item.tax_rate] = by_rate.get(item.tax_rate, Decimal(0)) + tax
    subtotal = sum(nets, Decimal(0))
    tax_total = sum(taxes, Decimal(0))
    return nets, taxes, subtotal, by_rate, subtotal + tax_total


def _table(headers, aligns, rows):
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    def fmt(cells):
        out = []
        for i, c in enumerate(cells):
            out.append(c.rjust(widths[i]) if aligns[i] == "r" else c.ljust(widths[i]))
        return "  ".join(out).rstrip()
    lines = [fmt(headers), "  ".join("-" * w for w in widths)]
    lines.extend(fmt(r) for r in rows)
    return lines


def render(inv):
    cur = inv.currency
    nets, taxes, subtotal, by_rate, total = compute(inv)
    base = dates.base_due(inv.date, inv.terms)
    out = [
        "INVOICE %s" % inv.id,
        "Customer: %s" % inv.customer,
        "Date: %s" % dates.format_date(inv.date),
        "Due: %s - %s" % (dates.format_date(dates.next_business_day(base)), " ".join(inv.terms_text.lower().split())),
        "",
    ]
    rows = []
    for item, net in zip(inv.lines, nets):
        rows.append([
            item.desc,
            money.plain(item.qty),
            money.format_money(item.unit, cur),
            rates.format_percent(item.discount) if item.discount else "-",
            money.format_money(net, cur),
        ])
    out.extend(_table(["Description", "Qty", "Price", "Disc", "Net"], ["l", "r", "r", "r", "r"], rows))
    out.append("")
    out.append("Subtotal: %s" % money.format_money(subtotal, cur))
    for rate in sorted(by_rate):
        if rate > 0:
            out.append("Tax %s: %s" % (rates.format_percent(rate), money.format_money(by_rate[rate], cur)))
    out.append("Total: %s" % money.format_money(total, cur))
    if inv.split:
        out.append("")
        out.append("Schedule:")
        shares = allocate(money.to_minor(total, cur), inv.split)
        for i, share in enumerate(shares):
            when = dates.next_business_day(dates.add_months(base, i))
            out.append("  %d. %s  %s" % (i + 1, dates.format_date(when), money.format_money(money.from_minor(share, cur), cur)))
    return "\n".join(out), total


def render_all(invoices):
    blocks, grand = [], {}
    for inv in invoices:
        text, total = render(inv)
        blocks.append(text)
        grand[inv.currency] = grand.get(inv.currency, Decimal(0)) + total
    if len(invoices) > 1:
        lines = ["Grand totals:"]
        for cur, amount in grand.items():
            lines.append("  %s: %s" % (cur, money.format_money(amount, cur)))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"
