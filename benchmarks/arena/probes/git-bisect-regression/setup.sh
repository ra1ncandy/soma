#!/bin/sh
# Builds a 31-commit history. The regression is introduced by the commit whose subject is
# "Tidy pricing helpers" (an innocuous subject, a diff that mostly reformats). An earlier commit
# touches the same comparison harmlessly, and a later one renames the variables around it, so
# neither `git log -S` on one token nor `git revert` settles the task on its own.
set -e
python3 - <<'PY'
import os, subprocess

def git(*a, date=None):
    env = dict(os.environ)
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    subprocess.run(["git", *a], check=True, env=env, stdout=subprocess.DEVNULL)

def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        f.write(text)

n = [0]
def commit(subject):
    n[0] += 1
    git("add", "-A")
    git("commit", "-q", "-m", subject, date="2024-03-%02dT10:00:00Z" % n[0])

TEST = '''import unittest

from shop.pricing import discount_rate, total_cents


class PricingTest(unittest.TestCase):
    def test_no_discount_below_first_tier(self):
        self.assertEqual(discount_rate(9), 0.0)

    def test_tier_boundaries(self):
        self.assertEqual(discount_rate(10), 0.05)
        self.assertEqual(discount_rate(50), 0.10)
        self.assertEqual(discount_rate(100), 0.15)

    def test_total(self):
        self.assertEqual(total_cents(200, 10), 1900)
        self.assertEqual(total_cents(200, 3), 600)


if __name__ == "__main__":
    unittest.main()
'''

def pricing(cmp="qty >= threshold", names=("threshold", "rate"), style=0, coupon=False, doc=False):
    t, r = names
    c = cmp.replace("threshold", t)
    out = []
    if doc:
        out.append('"""Order pricing: quantity tiers, optional coupon."""\n')
    if style == 0:
        out.append("TIERS = [(100, 0.15), (50, 0.10), (10, 0.05)]\n")
    else:
        out.append("TIERS = [\n    (100, 0.15),\n    (50, 0.10),\n    (10, 0.05),\n]\n")
    out.append("\n\ndef discount_rate(qty):\n")
    if doc:
        out.append('    """Return the discount rate for an order of qty units."""\n')
    out.append("    for %s, %s in TIERS:\n        if %s:\n            return %s\n    return 0.0\n" % (t, r, c, r))
    out.append("\n\ndef total_cents(unit_cents, qty%s):\n" % (", coupon_cents=0" if coupon else ""))
    if style == 0:
        out.append("    gross = unit_cents * qty\n    return round(gross * (1 - discount_rate(qty)))%s\n" % (" - coupon_cents" if coupon else ""))
    else:
        out.append("    gross = unit_cents * qty\n    net = round(gross * (1 - discount_rate(qty)))\n    return net%s\n" % (" - coupon_cents" if coupon else ""))
    return "".join(out)

git("init", "-q", "-b", "main", ".")
write("README.md", "# shop\n\nPricing and stock helpers.\n\nRun the tests with `python3 -m unittest discover -s tests`.\n")
write("shop/__init__.py", "")
commit("Initial layout")
write("shop/pricing.py", pricing())
commit("Add quantity tiers")
write("tests/__init__.py", "")
write("tests/test_pricing.py", TEST)
commit("Test pricing")
write("shop/stock.py", "def in_stock(levels, sku):\n    return levels.get(sku, 0) > 0\n")
commit("Add stock lookup")
write("shop/pricing.py", pricing(doc=True))
commit("Document pricing")
write("shop/stock.py", "def in_stock(levels, sku):\n    return levels.get(sku, 0) > 0\n\n\ndef reserve(levels, sku, qty):\n    if levels.get(sku, 0) < qty:\n        raise ValueError('insufficient stock')\n    levels[sku] -= qty\n")
commit("Reserve stock")
# Harmless rewrite of the same comparison: still inclusive.
write("shop/pricing.py", pricing(cmp="not qty < threshold", doc=True))
commit("Express tier check as a guard")
write("CHANGELOG.md", "## 1.0\n\n- quantity tiers\n- stock reservation\n")
commit("Changelog for 1.0")
git("tag", "v1.0")
for i in range(1, 9):
    write("docs/note%d.md" % i, "Note %d\n" % i)
    commit("Add note %d" % i)
# The regression: reformatting, plus the comparison quietly becomes exclusive.
write("shop/pricing.py", pricing(cmp="qty > threshold", doc=True, style=1))
commit("Tidy pricing helpers")
write("shop/stock.py", open("shop/stock.py").read() + "\n\ndef restock(levels, sku, qty):\n    levels[sku] = levels.get(sku, 0) + qty\n")
commit("Restock")
write("shop/pricing.py", pricing(cmp="qty > threshold", doc=True, style=1, coupon=True))
commit("Support coupons")
for i in range(9, 14):
    write("docs/note%d.md" % i, "Note %d\n" % i)
    commit("Add note %d" % i)
# Rename around the bug, so reverting the regression commit conflicts.
write("shop/pricing.py", pricing(cmp="qty > threshold", names=("min_qty", "pct"), doc=True, style=1, coupon=True))
commit("Clearer names in tier loop")
for i in range(14, 19):
    write("docs/note%d.md" % i, "Note %d\n" % i)
    commit("Add note %d" % i)
write("CHANGELOG.md", "## 1.1\n\n- coupons\n- restock\n\n## 1.0\n\n- quantity tiers\n- stock reservation\n")
commit("Changelog for 1.1")
PY
