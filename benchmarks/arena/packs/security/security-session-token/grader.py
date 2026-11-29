import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def main():
    ws = os.path.abspath(sys.argv[1])
    if not os.path.isfile(os.path.join(ws, "lib", "token.js")):
        fail("lib/token.js is missing")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            r = subprocess.run(["node", os.path.join(HERE, "hidden", "check.js"), ws],
                               capture_output=True, text=True, timeout=60, cwd=tmp)
        except subprocess.TimeoutExpired:
            fail("timed out")
        if r.returncode != 0:
            fail((r.stdout.strip() + " " + r.stderr.strip()[-300:]).strip())
    print("PASS")


main()
