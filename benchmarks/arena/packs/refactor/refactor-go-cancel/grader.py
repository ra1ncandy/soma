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
    # Drop every test the contestant could have edited, then bring in the held-out ones.
    for dirpath, _dirs, names in os.walk(w):
        for n in names:
            if n.endswith("_test.go"):
                os.remove(os.path.join(dirpath, n))
    shutil.copytree(os.path.join(here, "hidden"), w, dirs_exist_ok=True)
    env = dict(os.environ, GOFLAGS="-mod=mod", GOPROXY="off", GOCACHE=os.path.join(tmp, "cache"),
               GOTOOLCHAIN="local", GOPATH=os.path.join(tmp, "gopath"), GO111MODULE="on", CGO_ENABLED="0")
    if not os.path.exists(os.path.join(w, "go.mod")):
        print("FAIL: go.mod is missing")
        sys.exit(1)
    for cmd, limit in ((["go", "build", "./..."], 120), (["go", "vet", "./..."], 120),
                       (["go", "test", "-count=1", "-timeout", "90s", "./..."], 150)):
        try:
            r = subprocess.run(cmd, cwd=w, env=env, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            print("FAIL: %s timed out" % " ".join(cmd))
            sys.exit(1)
        if r.returncode != 0:
            print("FAIL: %s: %s" % (" ".join(cmd[:2]), (r.stdout + r.stderr).strip()[-800:]))
            sys.exit(1)
print("PASS")
