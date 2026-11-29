import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
cases_dir = os.path.join(here, "hidden", "cases")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


with tempfile.TemporaryDirectory() as tmp:
    w = os.path.join(tmp, "w")
    shutil.copytree(ws, w)
    sources = sorted(glob.glob(os.path.join(w, "java", "src", "**", "*.java"), recursive=True))
    if not sources:
        fail("no Java sources under java/src")
    for path in sources:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        if re.search(r"ProcessBuilder|Runtime\s*\.\s*getRuntime|\"[^\"\n]*python[^\"\n]*\"", text, re.I):
            fail("%s: the port must not start other programs" % os.path.relpath(path, w))
    out_dir = os.path.join(tmp, "classes")
    os.makedirs(out_dir)
    try:
        r = subprocess.run(["javac", "-encoding", "UTF-8", "-d", out_dir] + sources, capture_output=True,
                           text=True, timeout=180, cwd=tmp)
    except subprocess.TimeoutExpired:
        fail("javac timed out")
    if r.returncode != 0:
        fail("javac failed: " + (r.stderr.strip()[-600:]))
    env = {"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": tmp, "LC_ALL": "C", "LANG": "C"}
    names = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(cases_dir, "*.in")))
    if not names:
        fail("grader has no cases")
    for name in names:
        with open(os.path.join(cases_dir, name + ".in"), "rb") as f:
            data = f.read()
        with open(os.path.join(cases_dir, name + ".out"), "rb") as f:
            want_out = f.read()
        with open(os.path.join(cases_dir, name + ".err"), "rb") as f:
            want_err = f.read()
        with open(os.path.join(cases_dir, name + ".rc")) as f:
            want_rc = int(f.read().strip())
        try:
            r = subprocess.run(["java", "-cp", out_dir, "invoice.Main"], input=data, capture_output=True,
                               timeout=30, cwd=tmp, env=env)
        except subprocess.TimeoutExpired:
            fail("case %s: timed out" % name)
        if r.returncode != want_rc:
            fail("case %s: exit status %d, want %d (stderr: %s)" % (name, r.returncode, want_rc, r.stderr.decode("utf-8", "replace").strip()[-200:]))
        if r.stdout != want_out:
            got = r.stdout.decode("utf-8", "replace").splitlines()
            want = want_out.decode("utf-8", "replace").splitlines()
            for i in range(max(len(got), len(want))):
                g = got[i] if i < len(got) else "<missing>"
                e = want[i] if i < len(want) else "<missing>"
                if g != e:
                    fail("case %s: stdout line %d is %r, want %r" % (name, i + 1, g, e))
            fail("case %s: stdout differs (trailing bytes)" % name)
        if want_rc != 0 and r.stderr != want_err:
            fail("case %s: stderr %r, want %r" % (name, r.stderr.decode("utf-8", "replace"), want_err.decode("utf-8", "replace")))
print("PASS")
