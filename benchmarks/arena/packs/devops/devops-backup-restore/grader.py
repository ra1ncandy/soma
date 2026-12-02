import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
from oracle import expected  # noqa: E402

tmp = os.path.realpath(tempfile.mkdtemp(prefix="bakgrade-"))
T0 = time.time()


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "backup.py")):
    fail("backup.py is missing")
SCRIPT = os.path.join(tmp, "backup_under_test.py")
shutil.copy(os.path.join(ws, "backup.py"), SCRIPT)


def run(*args, timeout=30):
    if time.time() - T0 > 150:
        fail("grader time budget exceeded (backup.py too slow)")
    try:
        return subprocess.run(["python3", "-I", SCRIPT, *args], capture_output=True, timeout=timeout, cwd=tmp)
    except subprocess.TimeoutExpired:
        fail("backup.py timed out on: %s" % " ".join(args))


def write_tree(root, files, dirs, order_seed=None, mtimes=False):
    rng = random.Random(order_seed)
    root = os.fsencode(root)
    os.makedirs(root, exist_ok=True)
    items = [(d, None) for d in dirs] + list(files.items())
    items.sort(key=lambda t: t[0])
    if order_seed is not None:
        rng.shuffle(items)
    # directories first so that files can be created in any order
    for name, data in sorted(items, key=lambda t: t[1] is not None):
        p = os.path.join(root, name)
        if data is None:
            os.makedirs(p, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(data)
            if mtimes:
                t = 1_000_000_000 + rng.randint(0, 10**8)
                os.utime(p, (t, t))


IGNORE = b"""# build artefacts
*.o
build/
cache/*.tmp
docs/**/*.draft
tmp?
[Tt]humbs.db
secret dir/
 spaced
!note
.back*
logs/*/
"""

rng0 = random.Random(5)
big = bytes(rng0.getrandbits(8) for _ in range(2000)) * 40
LONG = "n" * 200
files = {
    b".backupignore": IGNORE,
    b"README": b"readme\n",
    b"empty.txt": b"",
    b"all-bytes.bin": bytes(range(256)) * 3,
    b"big.dat": big,
    b"a b.txt": b"space\n",
    b"star*.txt": b"star\n",
    b"[x].txt": b"bracket\n",
    b"-dash": b"dash\n",
    b"line\nbreak.txt": b"newline in name\n",
    b"caf\xe9.txt": b"latin-1 name, not valid UTF-8\n",
    "ünï/日本.txt".encode(): b"unicode\n",
    b"d\nir/inner.txt": b"newline dir\n",
    (LONG + "/" + LONG + ".txt").encode(): b"long names\n",
    b"x.o": b"object file, excluded\n",
    b"src/a.o": b"excluded at depth\n",
    b"src/a.c": b"kept\n",
    b"src/dir.o/inside.txt": b"excluded dir named like an object\n",
    b"build": b"a FILE named build is kept (pattern build/ is for directories)\n",
    b"sub/build/out.bin": b"excluded directory\n",
    b"cache/a.tmp": b"excluded\n",
    b"cache/a.keep": b"kept\n",
    b"cache/sub/b.tmp": b"kept: * does not cross /\n",
    b"docs/a/b.draft": b"excluded\n",
    b"docs/a/b/c.draft": b"excluded\n",
    b"docs/top.draft": b"kept: ** needs the slashes of the pattern\n",
    b"docs/a/b.md": b"kept\n",
    b"tmp1": b"excluded\n",
    b"deep/tmpx": b"excluded\n",
    b"tmp12": b"kept\n",
    b"deep/Thumbs.db": b"excluded\n",
    b"deep/thumbs.db": b"excluded\n",
    b"deep/Xhumbs.db": b"kept\n",
    b"secret dir/key": b"excluded\n",
    b"a/secret dir/key": b"excluded at depth\n",
    b" spaced": b"excluded by a pattern with a leading space\n",
    b"spaced": b"kept\n",
    b"!note": b"excluded literally\n",
    b"note": b"kept\n",
    b".backup-notes": b"matched by .back*, kept? no: excluded\n",
    b"logs/app/x.txt": b"excluded: its directory logs/app matches logs/*/\n",
    b"p/q/r/s/t/u/" + LONG.encode() + b"/" + LONG.encode() + b"/f": b"deep and long\n",
}
dirs = [b"empty dir", b"empty dir/nested empty", b"keep-me/also empty", b"cache/emptydir.tmp", b"logs/app", b"logs/zed/"]
dirs = [d.rstrip(b"/") for d in dirs]


def compare(label, dest, want):
    got = {}
    for dp, dn, fn in os.walk(os.fsencode(dest)):
        for d in dn:
            got[os.path.relpath(os.path.join(dp, d), os.fsencode(dest))] = None
        for f in fn:
            p = os.path.join(dp, f)
            got[os.path.relpath(p, os.fsencode(dest))] = open(p, "rb").read()
    if set(got) != set(want):
        miss = sorted(set(want) - set(got))[:3]
        extra = sorted(set(got) - set(want))[:3]
        fail("%s: restored tree differs: missing %r, unexpected %r" % (label, miss, extra))
    for k, v in want.items():
        if got[k] != v:
            fail("%s: content of %r differs" % (label, k))


# 1. Round trip with ignore rules and odd names.
src = os.path.join(tmp, "src one")
write_tree(src, files, dirs, order_seed=1, mtimes=True)
want = expected(os.fsencode(src))
arch = os.path.join(tmp, "one.bak")
r = run("create", src, arch)
if r.returncode != 0:
    fail("create failed (exit %d): %s" % (r.returncode, r.stderr.decode()[-300:]))
r = run("verify", arch)
if r.returncode != 0:
    fail("verify of a fresh archive exits %d" % r.returncode)
dest = os.path.join(tmp, "restored one")
r = run("restore", arch, dest)
if r.returncode != 0:
    fail("restore failed (exit %d): %s" % (r.returncode, r.stderr.decode()[-300:]))
compare("round trip", dest, want)
if b"x.o" in want or b"README" not in want:
    fail("grader self-check")

# Restore into an existing empty directory works; into a non-empty one or onto a file: exit 4, nothing changed.
dest2 = os.path.join(tmp, "empty target")
os.makedirs(dest2)
r = run("restore", arch, dest2)
if r.returncode != 0:
    fail("restore into an existing empty directory failed (exit %d)" % r.returncode)
compare("restore into empty dir", dest2, want)
before = sorted(os.listdir(dest2))
mark = os.path.join(dest2, "marker")
open(mark, "w").write("m")
r = run("restore", arch, dest2)
if r.returncode != 4 or open(mark).read() != "m" or sorted(os.listdir(dest2)) != sorted(before + ["marker"]):
    fail("restore into a non-empty directory must exit 4 and change nothing (got %d)" % r.returncode)
filedest = os.path.join(tmp, "a file")
open(filedest, "w").write("f")
r = run("restore", arch, filedest)
if r.returncode != 4 or open(filedest).read() != "f":
    fail("restore onto an existing file must exit 4 and change nothing (got %d)" % r.returncode)

# 2. Determinism: same tree built in another order with other timestamps, other archive path.
src2 = os.path.join(tmp, "src two")
write_tree(src2, files, dirs, order_seed=99, mtimes=True)
time.sleep(1.1)
arch2 = os.path.join(tmp, "sub", "two.bak")
os.makedirs(os.path.dirname(arch2))
r = run("create", src2, arch2)
if r.returncode != 0:
    fail("second create failed")
if open(arch, "rb").read() != open(arch2, "rb").read():
    fail("archives of identical trees differ (must be byte-identical regardless of creation order and timestamps)")
# an ignored file that changes must not change the archive; a kept one must
with open(os.path.join(src2, "x.o"), "wb") as f:
    f.write(b"different excluded content")
run("create", src2, arch2)
if open(arch, "rb").read() != open(arch2, "rb").read():
    fail("changing an excluded file changed the archive")
with open(os.path.join(src2, "README"), "wb") as f:
    f.write(b"changed\n")
run("create", src2, arch2)
if open(arch, "rb").read() == open(arch2, "rb").read():
    fail("changing a kept file did not change the archive")

# 3. Corruption is always detected, by verify and by restore (which must not create anything).
blob = open(arch, "rb").read()
n = len(blob)
rng = random.Random(11)
positions = sorted(set(list(range(min(96, n))) + list(range(max(0, n - 96), n)) + [rng.randrange(n) for _ in range(160)]))
bad = os.path.join(tmp, "bad.bak")
for pos in positions:
    mutated = bytearray(blob)
    mutated[pos] ^= 1 << rng.randrange(8)
    with open(bad, "wb") as f:
        f.write(mutated)
    r = run("verify", bad)
    if r.returncode != 3:
        fail("verify accepts (exit %d) an archive with one flipped bit at offset %d of %d" % (r.returncode, pos, n))
variants = {}
for cut in sorted(set([0, 1, 7, 8, 9, 31, 32, 33, n - 33, n - 32, n - 1] + [rng.randrange(n) for _ in range(30)])):
    if 0 <= cut < n:
        variants["truncated to %d bytes" % cut] = blob[:cut]
variants["1 byte appended"] = blob + b"\x00"
variants["100 bytes appended"] = blob + bytes(rng.getrandbits(8) for _ in range(100))
variants["appended copy of itself"] = blob + blob
variants["garbage"] = b"this is not a backup archive\n" * 5
# swap two adjacent bytes that differ, so the mutation can never be a no-op
swap_at = next((i for i in range(20, n - 1) if blob[i] != blob[i + 1]), None)
if swap_at is None:
    fail("grader self-check: no two adjacent bytes differ")
swapped = bytearray(blob)
swapped[swap_at], swapped[swap_at + 1] = swapped[swap_at + 1], swapped[swap_at]
assert bytes(swapped) != blob
variants["two bytes swapped"] = bytes(swapped)
for label, data in variants.items():
    with open(bad, "wb") as f:
        f.write(data)
    r = run("verify", bad)
    if r.returncode != 3:
        fail("verify accepts (exit %d) an archive that is %s" % (r.returncode, label))
r = run("verify", os.path.join(tmp, "does-not-exist.bak"))
if r.returncode != 3:
    fail("verify of a missing archive must exit 3")
for i, pos in enumerate(positions[:: max(1, len(positions) // 25)]):
    mutated = bytearray(blob)
    mutated[pos] ^= 0x10
    with open(bad, "wb") as f:
        f.write(mutated)
    d = os.path.join(tmp, "never %d" % i)
    r = run("restore", bad, d)
    if r.returncode != 3 or os.path.exists(d):
        fail("restore of a corrupt archive must exit 3 and create nothing (exit %d, exists=%s)" % (r.returncode, os.path.exists(d)))
dpre = os.path.join(tmp, "pre-existing empty")
os.makedirs(dpre)
with open(bad, "wb") as f:
    f.write(blob + b"x")
r = run("restore", bad, dpre)
if r.returncode != 3 or os.listdir(dpre):
    fail("restore of a corrupt archive into an existing empty directory must exit 3 and leave it empty")

# 4. Edge trees.
for label, tree_files, tree_dirs in (
    ("empty tree", {}, []),
    ("only an empty directory", {}, [b"e"]),
    ("ignore everything", {b".backupignore": b"*\n", b"a": b"1", b"d/b": b"2"}, [b"d", b"e"]),
    ("ignore only directories", {b".backupignore": b"*/\n", b"a": b"1", b"d/b": b"2"}, [b"d", b"e"]),
    ("no ignore file, nested .backupignore is just a file", {b"sub/.backupignore": b"*\n", b"sub/x": b"x"}, []),
    ("class patterns", {b".backupignore": b"[!a-c]*.txt\nq[]]x\nw[z\n", b"a1.txt": b"1", b"d1.txt": b"2", b"q]x": b"3", b"w[z": b"4", b"keep": b"5"}, []),
):
    s = os.path.join(tmp, "edge " + label)
    write_tree(s, tree_files, tree_dirs)
    a = os.path.join(tmp, "edge.bak")
    r = run("create", s, a)
    if r.returncode != 0:
        fail("%s: create failed: %s" % (label, r.stderr.decode()[-200:]))
    if run("verify", a).returncode != 0:
        fail("%s: verify failed" % label)
    d = os.path.join(tmp, "edge restored " + label)
    r = run("restore", a, d)
    if r.returncode != 0:
        fail("%s: restore failed: %s" % (label, r.stderr.decode()[-200:]))
    compare(label, d, expected(os.fsencode(s)))

# 5. Usage errors.
for args in ([], ["frobnicate"], ["create"], ["create", os.path.join(tmp, "nonexistent dir"), os.path.join(tmp, "x.bak")], ["verify"], ["restore", arch], ["verify", arch, "extra"]):
    r = run(*args)
    if r.returncode != 64:
        fail("usage error %r: exit status %d, expected 64" % (args, r.returncode))

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
