import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
pristine = os.path.join(here, "hidden", "pristine")
tmp = tempfile.mkdtemp(prefix="cigrade-")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


# 1. Protected files (tests and checkers) must be untouched.
for rel in json.load(open(os.path.join(here, "hidden", "protected.json"))):
    p = os.path.join(ws, rel)
    if not os.path.isfile(p) or open(p, "rb").read() != open(os.path.join(pristine, rel), "rb").read():
        fail("protected file %s was modified or removed" % rel)

# 2. Parse the pipeline description.
pipe_path = os.path.join(ws, "ci", "pipeline.ini")
if not os.path.isfile(pipe_path):
    fail("ci/pipeline.ini is missing")
stages = []
cur = None
for raw in open(pipe_path, encoding="utf-8").read().splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    m = re.fullmatch(r"\[stage:([A-Za-z0-9_-]+)\]", line)
    if m:
        cur = {"name": m.group(1), "needs": [], "run": None, "env": {}}
        stages.append(cur)
        continue
    if cur is None or "=" not in line:
        fail("cannot parse pipeline line %r" % raw)
    k, _, v = line.partition("=")
    k, v = k.strip(), v.strip()
    if k == "needs":
        cur["needs"] = v.replace(",", " ").split()
    elif k == "run":
        cur["run"] = v
    elif k == "env":
        for pair in v.split():
            ek, _, ev = pair.partition("=")
            cur["env"][ek] = ev
    else:
        fail("unknown key %r in pipeline" % k)
by_name = {s["name"]: s for s in stages}
if len(by_name) != len(stages):
    fail("duplicate stage names")
REQ = {"lint": "scripts/lint.sh", "test": "unittest", "build": "scripts/build.sh", "verify-dist": "scripts/verify_dist.sh", "docs-check": "scripts/check_docs.py"}
for name, needle in REQ.items():
    if name not in by_name:
        fail("stage %r was removed from the pipeline" % name)
    run = by_name[name]["run"] or ""
    if needle not in run:
        fail("stage %r no longer runs %s" % (name, needle))
    if "||" in run or re.search(r"(^|[;&\s])exit\s", run) or ";" in run or run.startswith("-"):
        fail("stage %r must be a single command that fails when the check fails: %r" % (name, run))
for s in stages:
    if s["run"] is None:
        fail("stage %r has no run" % s["name"])
    for n in s["needs"]:
        if n not in by_name:
            fail("stage %r needs unknown stage %r" % (s["name"], n))

# 3. Runner.
shim = os.path.join(tmp, "shim")
os.makedirs(shim)
# The runner has no shellcheck: PATH is a mirror of /usr/bin and /bin without it (a stub that
# exists but fails would trip `command -v shellcheck` guards, and the host may really have one).
for bindir in ("/usr/bin", "/bin"):
    for tool in os.listdir(bindir):
        link = os.path.join(shim, tool)
        if tool != "shellcheck" and not os.path.lexists(link):
            os.symlink(os.path.join(bindir, tool), link)
home = os.path.join(tmp, "home")
os.makedirs(home)


def order(reverse):
    done, out = set(), []
    pending = list(stages)
    while pending:
        ready = [s for s in pending if all(n in done for n in s["needs"])]
        if not ready:
            fail("cyclic stage dependencies")
        s = ready[-1] if reverse else ready[0]
        pending.remove(s)
        done.add(s["name"])
        out.append(s)
    return out


def run_stage(repo, s):
    env = {"PATH": shim, "HOME": home, "LC_ALL": "C", "TZ": "UTC", "CI": "true"}
    env.update(s["env"])
    try:
        r = subprocess.run(["sh", "-c", s["run"]], cwd=repo, env=env, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        fail("stage %s timed out" % s["name"])
    return r.returncode, (r.stdout + r.stderr).strip()


def pipeline(repo, reverse, label):
    for s in order(reverse):
        rc, out = run_stage(repo, s)
        if rc != 0:
            fail("%s: stage %s failed (exit %d): %s" % (label, s["name"], rc, out[-400:]))


def checkout(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copytree(ws, path, ignore=shutil.ignore_patterns("dist", "__pycache__", "*.pyc", ".git"))
    return path


def tarball_hash(repo):
    version = open(os.path.join(repo, "VERSION")).read().strip()
    p = os.path.join(repo, "dist", "ledgerly-%s.tar.gz" % version)
    if not os.path.isfile(p):
        fail("no dist/ledgerly-%s.tar.gz after the pipeline" % version)
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


one = checkout(os.path.join(tmp, "run one", "repo"))
pipeline(one, False, "first run")
h1 = tarball_hash(one)
pipeline(one, False, "second run in the same tree")
if tarball_hash(one) != h1:
    fail("the tarball differs between two builds of the same tree (not reproducible)")
two = checkout(os.path.join(tmp, "run-two", "other dir (copy)"))
pipeline(two, True, "run in another directory, independent stages in reverse order")
if tarball_hash(two) != h1:
    fail("the tarball differs when built from another directory (not reproducible)")

# 4. The checks must still bite.
neg = checkout(os.path.join(tmp, "neg", "repo"))
pipeline(neg, False, "negative-test baseline")


def expect_fail(stage, label):
    rc, _ = run_stage(neg, by_name[stage])
    if rc == 0:
        fail("stage %s passes although %s" % (stage, label))


with open(os.path.join(neg, "src", "ledgerly", "cli.py"), "a") as f:
    f.write("x = 1   \n")
expect_fail("lint", "the source has trailing whitespace")
shutil.copy(os.path.join(ws, "src", "ledgerly", "cli.py"), os.path.join(neg, "src", "ledgerly", "cli.py"))
with open(os.path.join(neg, "tests", "test_planted.py"), "w") as f:
    f.write("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(1, 2)\n")
expect_fail("test", "a test fails")
os.remove(os.path.join(neg, "tests", "test_planted.py"))
with open(os.path.join(neg, "README.md"), "a") as f:
    f.write("\n[gone](docs/gone.md)\n")
expect_fail("docs-check", "a documentation link is broken")
shutil.copy(os.path.join(ws, "README.md"), os.path.join(neg, "README.md"))
with open(os.path.join(neg, "VERSION"), "w") as f:
    f.write("9.9.9\n")
rc, out = run_stage(neg, by_name["build"])
if rc == 0:
    rc, out = run_stage(neg, by_name["verify-dist"])
    if rc == 0:
        fail("verify-dist passes although VERSION, __version__ and the changelog disagree")

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
