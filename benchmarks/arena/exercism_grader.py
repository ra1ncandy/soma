"""Grader for an imported Exercism exercise. Copied into each task as grader.py.

The contestant is given the exercise's tests. They are not trusted afterwards: the workspace is
copied to a scratch directory, the original tests (hidden/tests) are put back over it, and the
exercise's own test suite decides.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = json.load(open(os.path.join(HERE, "hidden", "grade.json")))
ws = sys.argv[1]


def fail(msg):
    print(msg.strip()[-1500:])
    print("FAIL")
    sys.exit(1)


def run(cmd, cwd, timeout, env=None):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env, errors="replace")
    except subprocess.TimeoutExpired:
        fail("timed out after %ds: %s" % (timeout, " ".join(cmd[:4])))
    return r.returncode, (r.stdout + "\n" + r.stderr)


scratch = tempfile.mkdtemp(prefix="exercism-grade-")
try:
    work = os.path.join(scratch, "w")
    # Regular files only: no symlinks out of the workspace, no build leftovers.
    shutil.copytree(ws, work, symlinks=False, ignore_dangling_symlinks=True,
                    ignore=shutil.ignore_patterns(".soma", ".git", "__pycache__", "*.pyc", "run_tests", "*.o"))
    tests = os.path.join(HERE, "hidden", "tests")
    for root, _, names in os.walk(tests):
        for n in names:
            src = os.path.join(root, n)
            dst = os.path.join(work, os.path.relpath(src, tests))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
    for rel in CONF["solution"]:
        if not os.path.isfile(os.path.join(work, rel)):
            fail("missing solution file " + rel)

    env = dict(os.environ, HOME=scratch, PYTHONDONTWRITEBYTECODE="1", TMPDIR=scratch)
    cache = os.path.join(os.path.expanduser("~"), ".cache", "soma-arena")
    lang = CONF["lang"]
    if lang == "python":
        mods = [t[:-3].replace("/", ".") for t in CONF["tests"]]
        code, out = run([sys.executable, "-m", "unittest", "-q", *mods], work, 120, env)
    elif lang == "go":
        env.update(GOCACHE=os.path.join(cache, "go-build"), GOPROXY="off", GOFLAGS="-mod=mod", GOTOOLCHAIN="local", GO111MODULE="on")
        code, out = run(["go", "test", "./..."], work, 300, env)
    elif lang == "cpp":
        # tests-main.cpp is Catch's whole implementation and the same in every exercise:
        # compile it once and keep the object file.
        main = os.path.join(work, "test", "tests-main.cpp")
        h = hashlib.sha256(open(main, "rb").read() + open(os.path.join(work, "test", "catch.hpp"), "rb").read()).hexdigest()[:16]
        os.makedirs(cache, exist_ok=True)
        obj = os.path.join(cache, "catch-main-%s.o" % h)
        if not os.path.exists(obj):
            tmp_obj = "%s.%d.tmp" % (obj, os.getpid())  # same filesystem as obj, so the rename is atomic
            code, out = run(["g++", "-std=c++17", "-O1", "-I.", "-c", "test/tests-main.cpp", "-o", tmp_obj], work, 300, env)
            if code != 0:
                fail("cannot build the test runner:\n" + out)
            os.replace(tmp_obj, obj)
        srcs = [s for s in CONF["solution"] if s.endswith(".cpp")] + CONF["tests"]
        code, out = run(["g++", "-std=c++17", "-O1", "-DEXERCISM_RUN_ALL_TESTS", "-I.", *srcs, obj, "-o", os.path.join(scratch, "t")], work, 300, env)
        if code != 0:
            fail("does not compile:\n" + out)
        code, out = run([os.path.join(scratch, "t")], work, 120, env)
    else:
        fail("unknown language " + lang)
    if code != 0:
        fail(out)
finally:
    shutil.rmtree(scratch, ignore_errors=True)
print("PASS")
