import gzip
import os
import random
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
from oracle import simulate  # noqa: E402

tmp = tempfile.mkdtemp(prefix="rotgrade-")
NOW = 1_700_000_000


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "rotate.py")):
    fail("rotate.py is missing")
SCRIPT = os.path.join(tmp, "rotate_under_test.py")
shutil.copy(os.path.join(ws, "rotate.py"), SCRIPT)

DIRS = ["logs", "logs/web", "audit", "nested dir"]
SECTION_POOL = [
    ("logs/*.log", ["app.log", "my app.log", ".hidden.log", "db[1].log", "x?.log", "web.log", "a.b.log", "a.log.old.log"]),
    ("logs/web/*", ["access", "error.log", ".dot", "site one"]),
    ("audit/[a-m]*", ["audit.log", "k.txt", "m", "zeta"]),
    ("nested dir/*.out", ["job 1.out", "job.out", "[x].out"]),
    ("*.log", ["root.log", ".rootdot.log"]),
]


def make_case(rng, idx):
    files, dirs = {}, set()
    sections = []
    pool = rng.sample(SECTION_POOL, rng.randint(1, 3))
    rotate_choices = [0, 1, 2, 3, 5, 4]
    for si, (glob, names) in enumerate(pool):
        d, _, pat = glob.rpartition("/")
        prefix = d + "/" if d else ""
        for part in range(1, len(d.split("/")) + 1) if d else []:
            dirs.add("/".join(d.split("/")[:part]))
        sec = {"glob": glob, "rotate": rotate_choices[(idx + si) % len(rotate_choices)],
               "minsize": rng.choice([1, 1, 5, 50]), "maxage": rng.choice([None, None, 1, 7, 30]),
               "compress": rng.random() < 0.6, "create": rng.random() < 0.5}
        sections.append(sec)
        age = sec["maxage"] or 7

        def mtime():
            return NOW - rng.choice([0, 3600, age * 86400 - 1, age * 86400, age * 86400 + 1, age * 86400 * 2, 100 * 86400, 5 * 86400])

        for name in names:
            if rng.random() < 0.75:
                files[prefix + name] = (rng.choice([b"", b"abc", b"0123456789" * 2, b"line\n" * 40, bytes(range(256))]), mtime())
            idxs = rng.sample(range(1, 8), rng.randint(0, 4))
            for n in idxs:
                gz = rng.random() < 0.5 and n >= 2 or rng.random() < 0.1
                payload = ("%s #%d\n" % (name, n)).encode() * rng.randint(1, 3)
                files[prefix + "%s.%d%s" % (name, n, ".gz" if gz else "")] = (payload, mtime())
    # Decoys: unrelated names, a directory that matches the glob, a rotated-looking name of a non-matching base.
    for d in DIRS:
        if d in dirs:
            files[d + "/notes.txt"] = (b"keep me\n", NOW - 100 * 86400)
    return files, dirs, sections


def write_tree(root, files, dirs):
    for d in dirs:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    for p, (data, mt) in files.items():
        path = os.path.join(root, p)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(gzip.compress(data, mtime=0) if p.endswith(".gz") else data)
        os.utime(path, (mt, mt))
    # a directory whose name looks like a live log must be ignored
    for d in dirs:
        os.makedirs(os.path.join(root, d, "dir.log.d"), exist_ok=True)
        os.makedirs(os.path.join(root, d, "isdir.log"), exist_ok=True)
        os.makedirs(os.path.join(root, d, "isdir"), exist_ok=True)
        os.makedirs(os.path.join(root, d, "rotdir.log.2"), exist_ok=True)


def config_text(sections):
    parts = []
    for i, s in enumerate(sections):
        parts.append("[section %d]\n# a comment\nglob = %s\nrotate = %d\nminsize = %d\n" % (i, s["glob"], s["rotate"], s["minsize"]))
        if s["maxage"] is not None:
            parts.append("maxage = %d\n" % s["maxage"])
        parts.append("compress = %s\ncreate = %s\n\n" % ("yes" if s["compress"] else "no", "yes" if s["create"] else "no"))
    return "".join(parts)


def snapshot(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        for d in dn:
            out[os.path.relpath(os.path.join(dp, d), root)] = None
        for f in fn:
            p = os.path.join(dp, f)
            out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out


def run(root, cfg, dry, now=NOW):
    cmd = ["python3", "-I", SCRIPT, "--config", cfg, "--root", root, "--now", str(now)] + (["--dry-run"] if dry else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30, cwd=tmp)
    except subprocess.TimeoutExpired:
        fail("rotate.py timed out")
    if r.returncode != 0:
        fail("rotate.py exited %d: %s" % (r.returncode, r.stderr.strip()[-300:]))
    return r.stdout.splitlines()


def check_tree(label, root, expected_files, dirs):
    actual = snapshot(root)
    want_names = set(expected_files) | set(d for d in actual if actual[d] is None)
    if set(actual) != want_names:
        fail("%s: files after rotation differ: missing %r, unexpected %r" % (
            label, sorted(want_names - set(actual))[:4], sorted(set(actual) - want_names)[:4]))
    for p, (data, _mt) in expected_files.items():
        got = actual[p]
        if p.endswith(".gz"):
            try:
                got = gzip.decompress(got)
            except (OSError, EOFError):
                fail("%s: %s is not valid gzip" % (label, p))
        if got != data:
            fail("%s: content of %s is wrong" % (label, p))


rng = random.Random(20240611)
for idx in range(70):
    files, dirs, sections = make_case(rng, idx)
    root = os.path.join(tmp, "work %d" % idx)
    os.makedirs(root)
    write_tree(root, files, dirs)
    cfg = os.path.join(tmp, "case%d.conf" % idx)
    with open(cfg, "w") as f:
        f.write(config_text(sections))
    want_files, want_lines = simulate(files, dirs, sections, NOW)
    label = "case %d" % idx
    before = snapshot(root)
    lines = run(root, cfg, True)
    if lines != want_lines:
        i = next((k for k in range(min(len(lines), len(want_lines))) if lines[k] != want_lines[k]), min(len(lines), len(want_lines)))
        fail("%s dry-run output differs at line %d: got %r, expected %r\nconfig:\n%s" % (
            label, i + 1, lines[i:i + 1], want_lines[i:i + 1], config_text(sections)))
    if snapshot(root) != before:
        fail("%s: --dry-run changed files" % label)
    lines = run(root, cfg, False)
    if lines != want_lines:
        fail("%s: output differs from the plan" % label)
    check_tree(label, root, want_files, dirs)
    # A second run ten days later: compressed files must have kept their original modification times.
    now2 = NOW + 10 * 86400
    want2, lines2 = simulate(want_files, dirs, sections, now2)
    got2 = run(root, cfg, False, now2)
    if got2 != lines2:
        fail("%s: second run (ten days later) printed %r, expected %r" % (label, got2[:3], lines2[:3]))
    check_tree(label + " (second run)", root, want2, dirs)
    shutil.rmtree(root)

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
