import os
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
PATTERN = 'check_*.py'
LAYOUT = ''  # where the importable package lives, relative to the workspace
EXTRA_ENV = {'TZ': 'EST5EDT'}

with tempfile.TemporaryDirectory() as tmp:
    w = os.path.join(tmp, "w")
    shutil.copytree(ws, w, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".soma", ".git"))
    shutil.rmtree(os.path.join(w, "tests"), ignore_errors=True)
    shutil.copytree(os.path.join(here, "hidden"), os.path.join(w, "tests"))
    open(os.path.join(w, "tests", "__init__.py"), "a").close()
    env = dict(os.environ, PYTHONPATH=os.path.join(w, LAYOUT) if LAYOUT else w, PYTHONDONTWRITEBYTECODE="1")
    env.update(EXTRA_ENV)
    try:
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", PATTERN, "-t", "."],
                           cwd=w, env=env, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        print("FAIL: hidden tests timed out")
        sys.exit(1)
    out = r.stderr + r.stdout
    if r.returncode != 0:
        print("FAIL: hidden tests failed: " + out.strip()[-900:])
        sys.exit(1)
    if "Ran 0 tests" in out or "Ran " not in out:
        print("FAIL: no hidden tests ran")
        sys.exit(1)
print("PASS")
