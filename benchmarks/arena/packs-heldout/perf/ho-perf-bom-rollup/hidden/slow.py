"""Bill-of-materials roll-up: total cost and piece count of every product.

usage: python3 rollup.py PARTS EDGES [ROOT ...]
"""
import sys

sys.setrecursionlimit(1000000)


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


def rollup(root, costs, children):
    """Returns (cost, count, cyclic, missing_parts) by expanding the structure under root."""
    missing = set()
    cyclic = [False]
    stack = []

    def expand(part):
        if part in stack:
            cyclic[0] = True
            return 0, 0
        if part not in costs:
            missing.add(part)
        kids = children.get(part)
        if not kids:
            return costs.get(part, 0), 1
        stack.append(part)
        cost = costs.get(part, 0)
        count = 0
        for child, qty in kids.items():
            c, n = expand(child)
            cost += qty * c
            count += qty * n
        stack.pop()
        return cost, count

    cost, count = expand(root)
    return cost, count, cyclic[0], missing


def main(argv):
    costs, children = load(argv[1], argv[2])
    roots = argv[3:]
    if not roots:
        is_child = set()
        for kids in children.values():
            is_child.update(kids)
        roots = sorted(p for p in costs if p not in is_child)
    out = []
    for root in roots:
        cost, count, cyclic, missing = rollup(root, costs, children)
        if cyclic:
            out.append("%s CYCLE" % root)
        elif missing:
            out.append("%s MISSING %s" % (root, min(missing)))
        else:
            out.append("%s %d %d" % (root, cost, count))
    sys.stdout.write("".join(line + "\n" for line in out))


main(sys.argv)
