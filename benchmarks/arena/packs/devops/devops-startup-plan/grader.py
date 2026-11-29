import os
import random
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
from oracle import KEYS, plan  # noqa: E402

tmp = tempfile.mkdtemp(prefix="plangrade-")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "plan.py")):
    fail("plan.py is missing")
SCRIPT = os.path.join(tmp, "plan_under_test.py")
shutil.copy(os.path.join(ws, "plan.py"), SCRIPT)


def run(args):
    try:
        return subprocess.run(["python3", "-I", SCRIPT] + args, capture_output=True, text=True, timeout=30, cwd=tmp)
    except subprocess.TimeoutExpired:
        fail("plan.py timed out")


def check(label, unitdir, target):
    want, code = plan(unitdir, target)
    r = run([unitdir, target])
    got = r.stdout.splitlines()
    if r.returncode != code:
        fail("%s: exit status %d, expected %d (expected output %r, got %r; stderr %s)" % (label, r.returncode, code, want[:4], got[:4], r.stderr.strip()[-200:]))
    if got != want:
        i = next((k for k in range(min(len(got), len(want))) if got[k] != want[k]), min(len(got), len(want)))
        fail("%s: stdout differs at line %d: got %r, expected %r" % (label, i + 1, got[i:i + 1], want[i:i + 1]))


# The workspace samples are checked against their own expected files too (they ship with the task).
SAMPLES = os.path.join(here, "hidden", "samples")
for s in sorted(os.listdir(SAMPLES)):
    d = os.path.join(SAMPLES, s)
    target = open(os.path.join(d, "TARGET")).read().strip()
    r = run([os.path.join(d, "units"), target])
    if r.stdout != open(os.path.join(d, "expected.out")).read() or str(r.returncode) != open(os.path.join(d, "expected.exit")).read().strip():
        fail("sample %s: wrong output or exit status" % s)

# Usage errors.
for args in ([], ["only-one"], [os.path.join(tmp, "nonexistent"), "x"], ["a", "b", "c"]):
    r = run(args)
    if r.returncode != 64:
        fail("usage error %r: exit status %d, expected 64" % (args, r.returncode))


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def style_list(rng, key, values):
    """Render key assignments for a list of values, in a randomly chosen style."""
    if not values:
        return ""
    sep = rng.choice(["=", " = ", "=\t"])
    mode = rng.randint(0, 2)
    if mode == 0:
        return "%s%s%s\n" % (key, sep, " ".join(values))
    if mode == 1:
        return "".join("%s%s%s\n" % (key, sep, v) for v in values)
    half = len(values) // 2
    out = ""
    if values[:half]:
        out += "%s%s%s  \n" % (key, sep, "   ".join(values[:half]))
    out += "# a comment\n" + "%s%s %s\n" % (key, sep, " ".join(values[half:])) if values[half:] else ""
    return out


def gen(rng, d, cyclic, missing_req, conflicts):
    n = rng.randint(6, 22)
    names = ["%s%d.%s" % (rng.choice(["web", "db", "cache", "job"]), i, rng.choice(["service", "service", "mount", "socket"])) for i in range(n)]
    names += ["main.target", "base.target"]
    rank = {nm: rng.random() for nm in names}
    props = {nm: {k: [] for k in KEYS} for nm in names}
    for nm in names:
        for other in rng.sample(names, rng.randint(0, 3)):
            if other == nm:
                continue
            kind = rng.choice(["After", "Before"])
            if (kind == "After" and rank[other] < rank[nm]) or (kind == "Before" and rank[nm] < rank[other]):
                if other not in props[nm][kind]:
                    props[nm][kind].append(other)
        for other in rng.sample(names, rng.randint(0, 3)):
            kind = rng.choice(["Requires", "Wants"])
            if other != nm and other not in props[nm][kind]:
                props[nm][kind].append(other)
    for other in rng.sample(names[:-2], rng.randint(2, 4)):
        props["main.target"][rng.choice(["Requires", "Wants"])].append(other)
    if rng.random() < 0.5:
        props[rng.choice(names)]["Wants"].append("ghost%d.service" % rng.randint(1, 3))
    if missing_req:
        props[rng.choice(names)]["Requires"].append("absent.service")
    if conflicts:
        a, b = rng.sample(names, 2)
        props[a]["Conflicts"].append(b)
        if rng.random() < 0.3:
            props[rng.choice(names)]["Conflicts"].append(rng.choice(names))
    if cyclic:
        for _ in range(rng.randint(1, 2)):
            cyc = rng.sample(names, rng.randint(2, 3))
            for i, a in enumerate(cyc):
                props[a]["After"].append(cyc[(i + 1) % len(cyc)])
    for nm in names:
        text = ""
        if rng.random() < 0.3:
            text += "[Install]\nWantedBy=main.target\nAfter=%s\n\n" % rng.choice(names)
        text += "[Unit]\nDescription=%s\n" % nm
        for key in KEYS:
            vals = list(props[nm][key])
            if vals and rng.random() < 0.2:
                text += "%s=%s\n%s=\n" % (key, " ".join(rng.sample(names, 2)), key)  # junk, then reset
            text += style_list(rng, key, vals)
        if rng.random() < 0.3:
            text += "\n[Service]\nExecStart=/bin/true\nAfter=%s\nRequires=%s\nConflicts=%s\n" % tuple(rng.choice(names) for _ in range(3))
        if rng.random() < 0.15:
            text += "\n[Unit]\n; second unit section\nWants=%s\n" % rng.choice(names[:-2])
        w(os.path.join(d, nm), text)
    # drop-ins
    for nm in rng.sample(names, rng.randint(0, 3)):
        extra = rng.choice(names)
        key = rng.choice(["After", "Before", "Wants", "Conflicts"])
        w(os.path.join(d, nm + ".d", "10-extra.conf"), "[Unit]\n%s=%s\n" % (key, extra))
        if rng.random() < 0.5:
            w(os.path.join(d, nm + ".d", "20-reset.conf"), "[Unit]\n%s=\n%s=%s\n" % (key, key, rng.choice(names)))
        w(os.path.join(d, nm + ".d", "notes.txt"), "[Unit]\nAfter=%s\n" % rng.choice(names))
    os.makedirs(os.path.join(d, "stray.d"), exist_ok=True)
    w(os.path.join(d, "stray.d", "10.conf"), "[Unit]\nAfter=main.target\n")  # no unit file: ignored
    os.makedirs(os.path.join(d, "subdir"), exist_ok=True)
    return names


rng = random.Random(4242)
for i in range(80):
    d = os.path.join(tmp, "u%d" % i)
    mode = i % 8
    gen(rng, d, cyclic=mode in (1, 5, 6), missing_req=mode == 2, conflicts=mode in (3, 6))
    check("random %d" % i, d, "main.target")
    if i % 5 == 0:
        check("random %d, other target" % i, d, "base.target")
check("missing target", os.path.join(tmp, "u0"), "nothing.target")

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
