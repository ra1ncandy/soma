import os
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))

with tempfile.TemporaryDirectory() as tmp:
    w = os.path.join(tmp, "w")
    shutil.copytree(ws, w)
    shutil.rmtree(os.path.join(w, "test"), ignore_errors=True)
    os.makedirs(os.path.join(w, "test"))
    shutil.copy(os.path.join(here, "hidden", "hidden.test.js"), os.path.join(w, "test", "hidden.test.js"))
    shutil.copytree(os.path.join(here, "hidden", "fixtures"), os.path.join(w, "test", "fixtures"))
    try:
        r = subprocess.run(["node", "--test", "test/"], cwd=w, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        print("FAIL: hidden tests timed out")
        sys.exit(1)
    if r.returncode != 0:
        out = r.stdout + r.stderr
        lines = [l for l in out.splitlines() if "not ok" in l or "Error" in l or "expected" in l or "actual" in l]
        print("FAIL: hidden tests failed: " + " | ".join(lines)[-800:])
        sys.exit(1)
print("PASS")
