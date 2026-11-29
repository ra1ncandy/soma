import os
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))

with tempfile.TemporaryDirectory() as tmp:
    w = os.path.join(tmp, "w")
    shutil.copytree(ws, w, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.rmtree(os.path.join(w, "tests"), ignore_errors=True)
    shutil.copytree(os.path.join(here, "hidden"), os.path.join(w, "tests"))
    open(os.path.join(w, "tests", "__init__.py"), "a").close()
    try:
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                           cwd=w, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        print("FAIL: hidden tests timed out")
        sys.exit(1)
    if r.returncode != 0:
        print("FAIL: hidden tests failed: " + (r.stderr.strip()[-700:] or r.stdout.strip()[-700:]))
        sys.exit(1)
print("PASS")
