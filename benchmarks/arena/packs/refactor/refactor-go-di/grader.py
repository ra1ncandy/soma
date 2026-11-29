import os
import re
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def go_files(root):
    for dirpath, _dirs, names in os.walk(root):
        for n in names:
            if n.endswith(".go") and not n.endswith("_test.go"):
                yield os.path.join(dirpath, n)


def check_no_global_state(root):
    """No package-level variables except sentinel errors and `var _ T = ...` assertions, no init(),
    and time.Now only inside package clock."""
    for path in go_files(root):
        rel = os.path.relpath(path, root)
        with open(path) as f:
            lines = f.read().splitlines()
        in_block = False
        for i, line in enumerate(lines, 1):
            if re.match(r"^func init\(\)", line):
                fail("%s:%d: init() is not allowed" % (rel, i))
            entry = None
            if in_block:
                if line.startswith(")"):
                    in_block = False
                    continue
                entry = line.strip()
            elif re.match(r"^var\s*\($", line):
                in_block = True
                continue
            elif line.startswith("var "):
                entry = line[4:].strip()
            if entry and not entry.startswith("//"):
                ok = entry.startswith("_ ") or re.search(r"=\s*(errors\.New|fmt\.Errorf)\(", entry)
                if not ok:
                    fail("%s:%d: package-level variable: %s" % (rel, i, entry[:80]))
            if "time.Now(" in line and not rel.startswith("clock" + os.sep) and not line.strip().startswith("//"):
                fail("%s:%d: time.Now outside package clock" % (rel, i))


with tempfile.TemporaryDirectory() as tmp:
    w = os.path.join(tmp, "w")
    shutil.copytree(ws, w)
    check_no_global_state(w)
    for dirpath, _dirs, names in os.walk(w):
        for n in names:
            if n.endswith("_test.go"):
                os.remove(os.path.join(dirpath, n))
    shutil.copytree(os.path.join(here, "hidden"), w, dirs_exist_ok=True)
    env = dict(os.environ, GOFLAGS="-mod=mod", GOPROXY="off", GOCACHE=os.path.join(tmp, "cache"),
               GOTOOLCHAIN="local", GOPATH=os.path.join(tmp, "gopath"), GO111MODULE="on", CGO_ENABLED="0")
    if not os.path.exists(os.path.join(w, "go.mod")):
        fail("go.mod is missing")
    for cmd, limit in ((["go", "build", "./..."], 120), (["go", "vet", "./..."], 120),
                       (["go", "test", "-count=1", "-timeout", "90s", "./..."], 150)):
        try:
            r = subprocess.run(cmd, cwd=w, env=env, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            fail("%s timed out" % " ".join(cmd))
        if r.returncode != 0:
            fail("%s: %s" % (" ".join(cmd[:2]), (r.stdout + r.stderr).strip()[-800:]))
print("PASS")
