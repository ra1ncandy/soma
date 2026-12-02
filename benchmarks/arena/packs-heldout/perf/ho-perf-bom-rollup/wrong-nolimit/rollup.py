"""Bill-of-materials roll-up: total cost and piece count of every product.

usage: python3 rollup.py PARTS EDGES [ROOT ...]
"""
import sys


def read_rows(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rows = []
    for n, line in enumerate(text.split("\n")):
        if n == 0:
            continue  # header
        line = line.strip()
        if not line:
            continue
        rows.append([c.strip() for c in line.split(",")])
    return rows


def load(parts_path, edges_path):
    costs = {}
    for part, cost in read_rows(parts_path):
        costs[part] = int(cost)
    children = {}
    for parent, child, qty in read_rows(edges_path):
        d = children.setdefault(parent, {})
        d[child] = d.get(child, 0) + int(qty)
    return costs, children


def main(argv):
    costs, children = load(argv[1], argv[2])
    roots = argv[3:]
    if not roots:
        is_child = set()
        for kids in children.values():
            is_child.update(kids)
        roots = sorted(p for p in costs if p not in is_child)
    done = {}
    active = set()

    def ev(part):
        if part in done:
            return done[part]
        active.add(part)
        kids = children.get(part, {})
        cyc = False
        miss = None if part in costs else part
        cost = costs.get(part, 0)
        count = 0 if kids else 1
        for child, q in kids.items():
            if child in active:
                cyc = True
                continue
            c, m, k, n = ev(child)
            cyc = cyc or c
            if m is not None and (miss is None or m < miss):
                miss = m
            cost += q * k
            count += q * n
        active.discard(part)
        done[part] = (cyc, miss, cost, count)
        return done[part]

    out = []
    for root in roots:
        cyc, miss, cost, count = ev(root)
        if cyc:
            out.append("%s CYCLE" % root)
        elif miss is not None:
            out.append("%s MISSING %s" % (root, miss))
        else:
            out.append("%s %d %d" % (root, cost, count))
    sys.stdout.write("".join(line + "\n" for line in out))


main(sys.argv)
