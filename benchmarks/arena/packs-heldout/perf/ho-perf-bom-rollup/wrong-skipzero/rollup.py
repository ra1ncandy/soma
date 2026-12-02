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
        if int(qty) == 0:
            continue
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

    done = {}  # part -> (cyclic, smallest missing part or None, cost, count)
    active = set()

    def frame(part):
        kids = children.get(part)
        items = list(kids.items()) if kids else []
        miss = None if part in costs else part
        return [part, items, 0, False, miss, costs.get(part, 0), 0 if items else 1]

    def evaluate(root):
        if root in done:
            return done[root]
        path = [frame(root)]
        active.add(root)
        while path:
            fr = path[-1]
            part, items, idx = fr[0], fr[1], fr[2]
            if idx == len(items):
                path.pop()
                active.discard(part)
                done[part] = (fr[3], fr[4], fr[5], fr[6])
                if path:
                    merge(path[-1], done[part])
                continue
            child = items[idx][0]
            if child in active:
                fr[3] = True
                fr[2] += 1
            elif child in done:
                merge(fr, done[child])
            else:
                active.add(child)
                path.append(frame(child))
        return done[root]

    def merge(fr, r):
        q = fr[1][fr[2]][1]
        fr[2] += 1
        if r[0]:
            fr[3] = True
        if r[1] is not None and (fr[4] is None or r[1] < fr[4]):
            fr[4] = r[1]
        fr[5] += q * r[2]
        fr[6] += q * r[3]

    out = []
    for root in roots:
        cyc, miss, cost, count = evaluate(root)
        if cyc:
            out.append("%s CYCLE" % root)
        elif miss is not None:
            out.append("%s MISSING %s" % (root, miss))
        else:
            out.append("%s %d %d" % (root, cost, count))
    sys.stdout.write("".join(line + "\n" for line in out))


main(sys.argv)
