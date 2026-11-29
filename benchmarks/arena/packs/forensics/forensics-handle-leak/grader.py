import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


# diagnosis (from the supplied trace)
try:
    with open(os.path.join(ws, "LEAKS.json")) as f:
        leaks = json.load(f)
except (OSError, ValueError):
    fail("LEAKS.json is missing or not valid JSON")
if not isinstance(leaks, dict) or set(leaks) != {"leaking_functions", "total_leaked"}:
    fail("LEAKS.json must have exactly the keys leaking_functions and total_leaked")
if not isinstance(leaks["leaking_functions"], list) or sorted(leaks["leaking_functions"]) != [
        "ingest.checksum.file_digest", "ingest.manifest.load_manifest"]:
    fail("LEAKS.json: wrong leaking_functions")
if isinstance(leaks["total_leaked"], bool) or leaks["total_leaked"] != 68:
    fail("LEAKS.json: wrong total_leaked")

# fix
pkg = os.path.join(ws, "ingest")
if not os.path.isdir(pkg):
    fail("ingest/ is missing")
for fn in sorted(os.listdir(pkg)):
    if fn.endswith(".py") and fn != "rsrc.py":
        with open(os.path.join(pkg, fn)) as f:
            try:
                tree = ast.parse(f.read())
            except SyntaxError:
                fail("syntax error in ingest/%s" % fn)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fnode = node.func
                name = fnode.id if isinstance(fnode, ast.Name) else (fnode.attr if isinstance(fnode, ast.Attribute) else "")
                if name in ("open", "fdopen", "NamedTemporaryFile", "TemporaryFile"):
                    fail("ingest/%s opens files without rsrc.open_file" % fn)


def drive(pkgroot, work):
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "hidden", "driver.py"), pkgroot, work],
                           capture_output=True, text=True, timeout=60, cwd=work,
                           env={"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        fail("driver timed out")
    if r.returncode != 0:
        fail("driver crashed: " + r.stderr.strip()[-300:])
    return json.loads(r.stdout.strip().splitlines()[-1])


with tempfile.TemporaryDirectory() as tmp:
    mine = os.path.join(tmp, "mine")
    shutil.copytree(pkg, os.path.join(mine, "ingest"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(HERE, "hidden", "rsrc.py"), os.path.join(mine, "ingest", "rsrc.py"))  # pristine tracker
    os.makedirs(os.path.join(tmp, "w1"))
    os.makedirs(os.path.join(tmp, "w2"))
    got = drive(mine, os.path.join(tmp, "w1"))
    want = drive(os.path.join(HERE, "hidden", "ref"), os.path.join(tmp, "w2"))
    expect_open = [["ingest.audit.audit", "a"]]
    if want["open"] != expect_open:
        fail("internal error: reference leaves %r open" % want["open"])
    if got["open"] != expect_open:
        extra = [h for h in got["open"] if h not in expect_open]
        sites = sorted(set(h[0] for h in extra))
        fail("%d handle(s) still open after the workload, from: %s" % (len(extra), ", ".join(sites)))
    if got["results"] != want["results"]:
        for a, b in zip(got["results"], want["results"]):
            if a != b:
                fail("behaviour changed at %s: got %r, want %r" % (a[0], a[1:], b[1:]))
        fail("behaviour changed (number of results differs)")
print("PASS")
