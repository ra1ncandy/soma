"""Input format.

A run reads invoices separated by lines containing only `---`. Blank lines and lines starting
with # are ignored everywhere. Inside an invoice every line is `key: value` with these keys:

  invoice: ID                   optional; default INV-NNN with NNN the 1-based position, 3 digits
  customer: TEXT                required
  currency: CODE                required, three capital letters
  date: YYYY-MM-DD              required
  terms: TERMS                  optional, default net 30 (see dates.parse_terms)
  tax: PERCENT                  optional default tax rate, default 0%
  line: DESC | QTY | UNIT [| DISCOUNT [| tax=PERCENT]]     at least one; fields are trimmed;
                                an empty DISCOUNT field means none; QTY may be negative or
                                fractional, UNIT is an amount (may be negative), DISCOUNT a
                                percent of at most 100%
  split: R1/R2/...              optional payment split, 2 to 12 positive integers

Errors are ValueError with the message `line N: ...` (N counts every input line from 1) or
`invoice K: ...` (K counts invoices from 1).
"""
import re
from decimal import Decimal

from invoice import dates, money, rates

KEYS = ("invoice", "customer", "currency", "date", "terms", "tax", "line", "split")
_QTY = re.compile(r"-?\d+(\.\d+)?")


class Line:
    def __init__(self, desc, qty, unit, discount, tax_rate):
        self.desc, self.qty, self.unit, self.discount, self.tax_rate = desc, qty, unit, discount, tax_rate


class Invoice:
    def __init__(self, number):
        self.number = number
        self.id = None
        self.customer = None
        self.currency = None
        self.date = None
        self.terms_text = "net 30"
        self.terms = dates.parse_terms("net 30")
        self.tax_rate = Decimal(0)
        self.lines = []
        self.split = None


def _parse_line_item(value, lineno, default_tax):
    parts = [p.strip() for p in value.split("|")]
    if not 3 <= len(parts) <= 5:
        raise ValueError("line %d: a line needs 3 to 5 fields" % lineno)
    desc, qty, unit = parts[0], parts[1], parts[2]
    if not desc:
        raise ValueError("line %d: empty description" % lineno)
    if not _QTY.fullmatch(qty):
        raise ValueError("line %d: bad quantity %r" % (lineno, qty))
    try:
        unit_price = money.parse_amount(unit)
    except ValueError:
        raise ValueError("line %d: bad unit price %r" % (lineno, unit)) from None
    discount = Decimal(0)
    if len(parts) >= 4 and parts[3]:
        try:
            discount = rates.parse_percent(parts[3])
        except ValueError:
            raise ValueError("line %d: bad discount %r" % (lineno, parts[3])) from None
        if discount > 1:
            raise ValueError("line %d: discount over 100%%" % lineno)
    tax = None
    if len(parts) == 5:
        if not parts[4].startswith("tax="):
            raise ValueError("line %d: unknown option %r" % (lineno, parts[4]))
        try:
            tax = rates.parse_percent(parts[4][4:])
        except ValueError:
            raise ValueError("line %d: bad tax %r" % (lineno, parts[4][4:])) from None
    return Line(desc[:24], Decimal(qty), unit_price, discount, tax)


def parse(text):
    blocks = [[]]
    for lineno, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if line == "---":
            blocks.append([])
        elif line and not line.startswith("#"):
            blocks[-1].append((lineno, line))
    blocks = [b for b in blocks if b]
    if not blocks:
        raise ValueError("no invoices")
    invoices = []
    for k, block in enumerate(blocks, 1):
        inv = Invoice(k)
        seen = set()
        for lineno, line in block:
            key, sep, value = line.partition(":")
            key, value = key.strip(), value.strip()
            if not sep or key not in KEYS:
                raise ValueError("line %d: unknown key %r" % (lineno, key))
            if key != "line" and key in seen:
                raise ValueError("line %d: duplicate %s" % (lineno, key))
            seen.add(key)
            try:
                if key == "invoice":
                    inv.id = value
                elif key == "customer":
                    inv.customer = value
                elif key == "currency":
                    if not re.fullmatch(r"[A-Z]{3}", value):
                        raise ValueError("bad currency %r" % value)
                    inv.currency = value
                elif key == "date":
                    inv.date = dates.parse_date(value)
                elif key == "terms":
                    inv.terms_text = value
                    inv.terms = dates.parse_terms(value)
                elif key == "tax":
                    inv.tax_rate = rates.parse_percent(value)
                elif key == "split":
                    parts = value.split("/")
                    if not 2 <= len(parts) <= 12 or not all(re.fullmatch(r"[1-9]\d*", p.strip()) for p in parts):
                        raise ValueError("bad split %r" % value)
                    inv.split = [int(p) for p in parts]
                else:
                    inv.lines.append((lineno, value))
            except ValueError as e:
                raise ValueError("line %d: %s" % (lineno, e)) from None
        for field in ("customer", "currency", "date"):
            if getattr(inv, field) is None:
                raise ValueError("invoice %d: missing %s" % (k, field))
        if not inv.lines:
            raise ValueError("invoice %d: no lines" % k)
        inv.lines = [_parse_line_item(v, n, inv.tax_rate) for n, v in inv.lines]
        for item in inv.lines:
            if item.tax_rate is None:
                item.tax_rate = inv.tax_rate
        if inv.id is None:
            inv.id = "INV-%03d" % k
        invoices.append(inv)
    return invoices
