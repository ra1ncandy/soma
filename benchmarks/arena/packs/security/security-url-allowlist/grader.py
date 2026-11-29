import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def main():
    ws = os.path.abspath(sys.argv[1])
    if not os.path.isfile(os.path.join(ws, "urlcheck.go")) or not os.path.isfile(os.path.join(ws, "go.mod")):
        fail("urlcheck.go or go.mod is missing")
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "pkg")
        os.makedirs(work)
        # Only the module's own non-test Go sources and go.mod are used; workspace tests are not trusted.
        for name in os.listdir(ws):
            src = os.path.join(ws, name)
            if name == "go.mod" or (name.endswith(".go") and not name.endswith("_test.go")):
                shutil.copy(src, os.path.join(work, name))
        shutil.copy(os.path.join(HERE, "hidden", "hidden_test.go"), os.path.join(work, "hidden_test.go"))
        env = dict(os.environ, GOFLAGS="-mod=mod", GOTOOLCHAIN="local", GOCACHE=os.path.join(tmp, "cache"),
                   GOPATH=os.path.join(tmp, "gopath"), HOME=tmp, GOPROXY="off", CGO_ENABLED="0")
        try:
            r = subprocess.run(["go", "test", "-count=1", "."], capture_output=True, text=True, timeout=240,
                               cwd=work, env=env)
        except subprocess.TimeoutExpired:
            fail("go test timed out")
        if r.returncode != 0:
            lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
            fail(" | ".join(lines[:8])[:700])
    print("PASS")


main()
