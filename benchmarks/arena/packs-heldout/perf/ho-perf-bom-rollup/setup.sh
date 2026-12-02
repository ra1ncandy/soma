mkdir -p data
python3 - <<'PY'
import random


def make_big(seed, chain=2500, layers=12, width=1500, fan=6):
    """A large bill of materials full of shared sub-assemblies, a cycle, missing parts and
    zero-quantity edges. Returns (parts_rows, edge_rows, explicit_roots)."""
    rng = random.Random(seed)
    parts = []
    edges = []

    def part(name, cost):
        parts.append((name, cost))

    # a long chain of diamonds: d_i -> d_{i+1} twice (directly and through s_i)
    for i in range(chain):
        part("d%04d" % i, rng.randint(1, 90))
        part("s%04d" % i, rng.randint(1, 90))
        edges.append(("d%04d" % i, "d%04d" % (i + 1), 2))
        edges.append(("d%04d" % i, "s%04d" % i, 1))
        edges.append(("s%04d" % i, "d%04d" % (i + 1), 1))
    part("d%04d" % chain, 5)

    # a layered wide DAG with heavy sharing
    for k in range(layers + 1):
        for j in range(width):
            part("L%02d_%04d" % (k, j), rng.randint(0, 500))
    for k in range(layers):
        for j in range(width):
            for t in rng.sample(range(width), fan):
                edges.append(("L%02d_%04d" % (k, j), "L%02d_%04d" % (k + 1, t), rng.randint(1, 3)))
    # a few parts in the bottom-but-one layer use a part nobody listed
    for j in (3, 77, 900):
        edges.append(("L%02d_%04d" % (layers - 1, j), "lost_%d" % (j % 5), 2))

    # a cycle, reached from several places, one of them only through a zero-quantity edge
    part("cyc_top", 10)
    part("cyc_a", 1)
    part("cyc_b", 2)
    part("cyc_c", 3)
    edges += [("cyc_top", "cyc_a", 2), ("cyc_a", "cyc_b", 1), ("cyc_b", "cyc_c", 4), ("cyc_c", "cyc_a", 1)]
    part("zero_cyc", 4)
    part("fine_leaf", 8)
    edges += [("zero_cyc", "fine_leaf", 3), ("zero_cyc", "cyc_b", 0)]
    part("self_loop", 1)
    edges.append(("self_loop", "self_loop", 1))
    part("over_cycle", 6)
    edges += [("over_cycle", "unlisted_asm", 1)]
    edges += [("unlisted_asm", "cyc_c", 1), ("unlisted_asm", "gone_for_good", 1)]  # cycle outranks missing

    # missing parts: the smallest name is not the first one met
    part("m_top", 20)
    part("m_mid", 5)
    edges += [("m_top", "m_mid", 2), ("m_mid", "zzz_ghost", 1), ("m_mid", "mmm_ghost", 3), ("m_mid", "aaa_ghost", 0)]
    part("m_zero", 9)
    edges += [("m_zero", "fine_leaf", 1), ("m_zero", "ghost_zero", 0)]
    edges += [("lost_asm", "fine_leaf", 2)]  # unlisted parent

    # an assembly whose edges all have quantity zero: it is not a leaf, and contributes no pieces
    part("all_zero", 7)
    edges += [("all_zero", "fine_leaf", 0)]
    part("uses_all_zero", 2)
    edges += [("uses_all_zero", "all_zero", 5), ("uses_all_zero", "fine_leaf", 1)]
    for n in range(40):
        part("iso_%02d" % n, rng.randint(0, 20))

    # duplicate edge rows add up; a later parts row replaces an earlier one
    part("dup_top", 1)
    part("dup_top", 2)
    edges += [("dup_top", "fine_leaf", 1), ("dup_top", "fine_leaf", 2), ("dup_top", "fine_leaf", 4)]

    rng.shuffle(edges)
    rng.shuffle(parts)
    # the "later parts row wins" rule needs dup_top's cost 2 to come last
    parts = [p for p in parts if p[0] != "dup_top"] + [("dup_top", 1), ("dup_top", 2)]
    roots = ["d0000", "d%04d" % (chain // 2), "L00_0000", "L05_0123", "cyc_top", "cyc_b", "zero_cyc", "self_loop",
             "over_cycle", "m_top", "m_mid", "m_zero", "lost_asm", "all_zero", "uses_all_zero", "dup_top",
             "no_such_part", "L10_0005", "L09_0007", "d0001", "m_top", "fine_leaf", "iso_07"]
    return parts, edges, roots


def render(parts, edges, rng=None, crlf=False, noise=False):
    eol = "\r\n" if crlf else "\n"
    pl = ["part,cost"] + ["%s,%d" % p for p in parts]
    el = ["parent,child,qty"] + ["%s,%s,%d" % e for e in edges]
    if noise:
        pl = [l.replace(",", " , ") if i % 3 == 0 else l for i, l in enumerate(pl)]
        pl.insert(2, "")
        el = [("  " + l + " ") if i % 4 == 1 else l for i, l in enumerate(el)]
        el.insert(3, "   ")
    return eol.join(pl) + eol, eol.join(el) + (eol if rng is None or rng.random() < 0.7 else "")


def make_small(rng):
    n = rng.randint(1, 11)
    names = ["p%d" % i for i in range(n)] + ["x_unlisted", "ghost%d" % rng.randint(0, 3)]
    listed = [nm for nm in names if rng.random() < 0.88]
    parts = [(nm, rng.randint(-5, 60)) for nm in listed]
    if listed and rng.random() < 0.3:
        parts.append((rng.choice(listed), rng.randint(0, 9)))  # later row replaces the earlier
    acyclic = rng.random() < 0.55
    edges = []
    for _ in range(rng.randint(0, 3 * n)):
        a, b = rng.choice(names), rng.choice(names)
        if acyclic:
            if a == b:
                continue
            if names.index(a) > names.index(b):
                a, b = b, a
        edges.append((a, b, rng.choice([0, 1, 1, 2, 3])))
    rng.shuffle(edges)
    roots = []
    if rng.random() < 0.6:
        roots = [rng.choice(names + ["nope"]) for _ in range(rng.randint(1, 5))]
    return parts, edges, roots

parts, edges, roots = make_big(4242)
pt, et = render(parts, edges)
open("data/parts.csv", "w").write(pt)
open("data/edges.csv", "w").write(et)
open("data/roots.txt", "w").write("\n".join(roots) + "\n")
PY
