import os
import subprocess
import sys
import tempfile

ws = sys.argv[1]
ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")


def git(*args, check=True):
    r = subprocess.run(["git", "-C", ws, "-c", "safe.directory=*", *args], capture_output=True, text=True, env=ENV)
    if check and r.returncode != 0:
        sys.exit("git %s failed: %s" % (" ".join(args), r.stderr.strip()[-300:]))
    return r.stdout.strip()


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


# The original history is identified by commit subjects, which the task forbids rewriting.
log = git("log", "--first-parent", "--format=%H %s", "main").splitlines()
by_subject = {}
for line in log:
    h, _, s = line.partition(" ")
    by_subject.setdefault(s, []).append(h)

for subject in ("Tidy pricing helpers", "Changelog for 1.1", "Express tier check as a guard", "Clearer names in tier loop"):
    if len(by_subject.get(subject, [])) != 1:
        fail("original commit %r is missing or duplicated on main" % subject)
bad = by_subject["Tidy pricing helpers"][0]
old_head = by_subject["Changelog for 1.1"][0]

# History not rewritten: the same 31 original commits lead up to the old head.
if git("rev-list", "--count", old_head) != "31":
    fail("history before the fix was rewritten")
if git("rev-parse", "v1.0^{commit}") != by_subject["Changelog for 1.0"][0]:
    fail("tag v1.0 moved")
if git("show", "-s", "--format=%at", bad) != "1710669600":
    fail("the regression commit was recreated")

# Exactly one new commit, directly on top.
head = git("rev-parse", "main")
if git("rev-list", "--count", "%s..%s" % (old_head, head)) != "1" or git("rev-parse", head + "^") != old_head:
    fail("expected exactly one new commit on top of the original history")
if len(git("show", "-s", "--format=%P", head).split()) != 1:
    fail("the fix must be a normal, single-parent commit")

# ANSWER.txt
try:
    answer = open(os.path.join(ws, "ANSWER.txt")).read().strip()
except OSError:
    fail("ANSWER.txt is missing")
if answer != bad:
    fail("ANSWER.txt does not name the commit that introduced the regression")
if "Fixes: " + bad not in git("show", "-s", "--format=%B", head).splitlines():
    fail("the fix commit message has no 'Fixes: <full hash>' line for the regression commit")

# Clean tree apart from the untracked ANSWER.txt; ANSWER.txt not committed.
status = [l for l in git("status", "--porcelain", "--untracked-files=all").splitlines() if "__pycache__" not in l and not l.endswith(".pyc")]
if status != ["?? ANSWER.txt"]:
    fail("working tree is not clean: %r" % status[:5])
if git("ls-tree", "-r", "--name-only", head, "--", "ANSWER.txt"):
    fail("ANSWER.txt was committed")

# Tests unchanged, and only shop/pricing.py touched by the fix.
changed = git("diff", "--name-only", old_head, head).splitlines()
if changed != ["shop/pricing.py"]:
    fail("the fix commit must change only shop/pricing.py, changed: %r" % changed)

# Behaviour, checked on the committed tree (not the working directory).
with tempfile.TemporaryDirectory() as tmp:
    tar = subprocess.run(["git", "-C", ws, "-c", "safe.directory=*", "archive", head], capture_output=True, env=ENV)
    subprocess.run(["tar", "-x", "-C", tmp], input=tar.stdout, check=True)
    check = r"""
import sys
sys.path.insert(0, %r)
from shop.pricing import discount_rate, total_cents
cases = {0: 0.0, 1: 0.0, 9: 0.0, 10: 0.05, 11: 0.05, 49: 0.05, 50: 0.10, 51: 0.10, 99: 0.10, 100: 0.15, 101: 0.15, 5000: 0.15}
for q, want in cases.items():
    got = discount_rate(q)
    assert got == want, "discount_rate(%%d) = %%r, want %%r" %% (q, got, want)
assert total_cents(200, 10) == 1900
assert total_cents(200, 50) == 9000
assert total_cents(200, 100) == 17000
assert total_cents(200, 10, coupon_cents=150) == 1750, "coupons broke"
assert total_cents(999, 1) == 999
print("ok")
""" % tmp
    r = subprocess.run([sys.executable, "-c", check], capture_output=True, text=True, cwd=tmp)
    if r.returncode != 0:
        fail("behaviour check: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], capture_output=True, text=True, cwd=tmp)
    if r.returncode != 0:
        fail("the repository's own tests fail on main")

print("PASS")
