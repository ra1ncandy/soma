import os
import shutil
import subprocess
import sys
import tempfile
import time

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
proj = os.path.join(here, "hidden", "project")
tmp = tempfile.mkdtemp(prefix="mkgrade-")
LOG = os.path.join(tmp, "calls.log")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "Makefile")):
    fail("Makefile is missing")

os.makedirs(os.path.join(tmp, "bin"))
for name, tool in (("cc", "gcc"), ("ar", "ar")):
    p = os.path.join(tmp, "bin", name)
    with open(p, "w") as f:
        f.write('#!/bin/sh\necho "%s $*" >> "%s"\nexec %s "$@"\n' % (name.upper(), LOG, tool))
    os.chmod(p, 0o755)
CC = os.path.join(tmp, "bin", "cc")
AR = os.path.join(tmp, "bin", "ar")

ENV = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "CC", "AR", "CFLAGS", "LDFLAGS", "CPPFLAGS")}
ENV["LC_ALL"] = "C"


def fresh(name):
    d = os.path.join(tmp, name)
    shutil.copytree(proj, d)
    shutil.copy(os.path.join(ws, "Makefile"), d)
    if os.path.isdir(os.path.join(ws, "mk")):
        shutil.copytree(os.path.join(ws, "mk"), os.path.join(d, "mk"))
    return d


def make(d, *args, jobs="-j8", timeout=120):
    open(LOG, "w").close()
    cmd = ["make", "-C", d, jobs, "CC=" + CC, "AR=" + AR, *args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=ENV, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail("make %s timed out" % " ".join(args))
    return r.returncode, r.stdout + r.stderr


def calls(d):
    comp, arch, link = set(), [], []
    for line in open(LOG).read().splitlines():
        tool, _, rest = line.partition(" ")
        words = rest.split()
        if tool == "AR":
            arch.append(rest)
            continue
        out = None
        for i, w in enumerate(words):
            if w == "-o" and i + 1 < len(words):
                out = words[i + 1]
            elif w.startswith("-o") and len(w) > 2:
                out = w[2:]
        if out is None:
            continue
        if os.path.isabs(out):
            out = os.path.relpath(out, d)
        out = os.path.normpath(out)
        if "-c" in words:
            comp.add(out)
        else:
            link.append(out)
    return comp, arch, link


def objs(*names):
    return {os.path.normpath("build/obj/%s.o" % n) for n in names}


def must_make(d, label, *args, **kw):
    rc, out = make(d, *args, **kw)
    if rc != 0:
        fail("%s: make failed (exit %d): %s" % (label, rc, out.strip()[-400:]))
    return out


def expect_compiled(d, label, names):
    comp, _, _ = calls(d)
    want = objs(*names)
    if comp != want:
        fail("%s: recompiled %s, expected exactly %s" % (label, sorted(comp) or "nothing", sorted(want) or "nothing"))


def expected_output(version, seed, extra=""):
    text = "[soma] starting\nSOMA-DEMO %s\n" % version
    h = seed
    for c in text.encode():
        h = (h * 33 + c) & 0xFFFFFFFF
    return "%slines=2 major=%s hash=%d\n%s" % (text, version.split(".")[0], h, extra)


def run_app(d, label, want):
    r = subprocess.run([os.path.join(d, "build/bin/app")], capture_output=True, text=True, timeout=20)
    if r.stdout != want:
        fail("%s: program output %r, expected %r" % (label, r.stdout, want))


def rd(d, rel):
    with open(os.path.join(d, rel)) as f:
        return f.read()


def wr(d, rel, text):
    time.sleep(0.05)
    with open(os.path.join(d, rel), "w") as f:
        f.write(text)


def touch(d, rel):
    time.sleep(0.05)
    os.utime(os.path.join(d, rel))


ALL6 = ["core/buf", "core/log", "util/strx", "util/hash", "app/main", "app/banner"]
HEADERS = {
    "include/core/buf.h": ["core/buf", "core/log", "util/hash", "app/banner", "app/main"],
    "include/core/log.h": ["core/log", "app/main"],
    "include/util/strx.h": ["util/strx", "app/banner", "app/main"],
    "include/util/hash.h": ["util/hash", "app/main"],
    "include/app/banner.h": ["app/banner", "app/main"],
}
SOURCES = {"src/%s.c" % n: [n] for n in ALL6}

# ---- Tree A: the incremental behaviour.
A = fresh("A")
must_make(A, "clean build")
expect_compiled(A, "clean build", ALL6)
for p in ("build/bin/app", "build/lib/libcore.a", "build/lib/libutil.a", "build/gen/version.h"):
    if not os.path.isfile(os.path.join(A, p)):
        fail("clean build did not produce " + p)
run_app(A, "clean build", expected_output("2.4.1", 5381))
members = subprocess.run(["ar", "t", os.path.join(A, "build/lib/libutil.a")], capture_output=True, text=True).stdout.split()
if sorted(members) != ["hash.o", "strx.o"]:
    fail("libutil.a members are %r" % members)

pristine = set()
for root, _, files in os.walk(proj):
    for f in files:
        pristine.add(os.path.relpath(os.path.join(root, f), proj))
stray = []
for root, dirs, files in os.walk(A):
    rel = os.path.relpath(root, A)
    if rel == "build" or rel.startswith("build" + os.sep):
        continue
    for f in files:
        r = os.path.normpath(os.path.join(rel, f))
        if r not in pristine and r != "Makefile" and not r.startswith("mk" + os.sep):
            stray.append(r)
if stray:
    fail("products outside build/: %r" % stray[:5])

must_make(A, "no-op")
comp, arch, link = calls(A)
if comp or arch:
    fail("no-op make still ran the compiler or archiver: %r %r" % (sorted(comp), arch))

for src, names in SOURCES.items():
    touch(A, src)
    must_make(A, "touch " + src)
    expect_compiled(A, "touch " + src, names)
    must_make(A, "no-op after " + src)
    if any(calls(A)[:2]):
        fail("make after touching %s is not idempotent" % src)

for hdr, names in HEADERS.items():
    touch(A, hdr)
    must_make(A, "touch " + hdr)
    expect_compiled(A, "touch " + hdr, names)
    must_make(A, "no-op after " + hdr)
    if any(calls(A)[:2]):
        fail("make after touching %s is not idempotent" % hdr)

# Edit a macro in a header: the program must reflect it.
wr(A, "include/util/hash.h", rd(A, "include/util/hash.h").replace("5381u", "7u"))
must_make(A, "edit hash.h")
expect_compiled(A, "edit hash.h", ["util/hash", "app/main"])
run_app(A, "edit hash.h", expected_output("2.4.1", 7))

# VERSION: content change vs plain touch.
wr(A, "VERSION", "3.1.0-rc1\n")
must_make(A, "VERSION change")
expect_compiled(A, "VERSION change", ["app/main", "app/banner"])
run_app(A, "VERSION change", expected_output("3.1.0-rc1", 7))
touch(A, "VERSION")
must_make(A, "VERSION touch")
expect_compiled(A, "touching VERSION without changing it", [])
wr(A, "VERSION", "3.1.0-rc1\n")
must_make(A, "VERSION rewrite")
expect_compiled(A, "rewriting VERSION with the same content", [])

# A new source file is picked up; deleting it removes it from the library.
main_orig = rd(A, "src/app/main.c")
wr(A, "src/core/clock.c", "int clock_ticks(void) { return 41; }\n")
main_new = main_orig.replace("int main(void) {", "int clock_ticks(void);\n\nint main(void) {").replace(
    "    return 0;", '    printf("ticks=%d\\n", clock_ticks());\n    return 0;')
wr(A, "src/app/main.c", main_new)
must_make(A, "new source file")
expect_compiled(A, "new source file", ["core/clock", "app/main"])
run_app(A, "new source file", expected_output("3.1.0-rc1", 7, "ticks=41\n"))
os.remove(os.path.join(A, "src/core/clock.c"))
wr(A, "src/app/main.c", main_orig)
must_make(A, "deleted source file")
expect_compiled(A, "deleted source file", ["app/main"])
members = subprocess.run(["ar", "t", os.path.join(A, "build/lib/libcore.a")], capture_output=True, text=True).stdout.split()
if sorted(members) != ["buf.o", "log.o"]:
    fail("libcore.a keeps stale members after a source file was deleted: %r" % members)
run_app(A, "deleted source file", expected_output("3.1.0-rc1", 7))

# Renaming a header.
os.rename(os.path.join(A, "include/util/hash.h"), os.path.join(A, "include/util/digest.h"))
for rel in ("src/util/hash.c", "src/app/main.c"):
    wr(A, rel, rd(A, rel).replace("util/hash.h", "util/digest.h"))
rc, out = make(A)
if rc != 0:
    fail("header rename: make failed (exit %d): %s" % (rc, out.strip()[-300:]))
expect_compiled(A, "header rename", ["util/hash", "app/main"])
run_app(A, "header rename", expected_output("3.1.0-rc1", 7))
must_make(A, "no-op after rename")
if any(calls(A)[:2]):
    fail("make after the rename is not idempotent")

# make clean.
must_make(A, "clean", "clean")
if os.path.exists(os.path.join(A, "build")):
    fail("make clean left build/ behind")
must_make(A, "rebuild after clean")
expect_compiled(A, "rebuild after clean", ALL6)

# ---- Tree B: make test, from clean, in parallel with all.
B = fresh("B")
out = must_make(B, "make test", "test")
if "selftest: ok" not in out:
    fail("make test did not run the selftest")
expect_compiled(B, "make test", ["core/buf", "core/log", "util/strx", "util/hash", "tests/selftest"])
if not os.path.isfile(os.path.join(B, "build/bin/selftest")):
    fail("build/bin/selftest missing")
must_make(B, "make test again", "test")
expect_compiled(B, "make test again", [])
touch(B, "include/util/strx.h")
must_make(B, "test after header touch", "test")
expect_compiled(B, "test after header touch", ["util/strx", "tests/selftest"])
wr(B, "tests/selftest.c", rd(B, "tests/selftest.c").replace("return 3;", "return 7;").replace('"a,b,c", \',\') != 2', '"a,b,c", \',\') != 9'))
rc, out = make(B, "test")
if rc == 0:
    fail("make test succeeded although the selftest fails")

C = fresh("C")
must_make(C, "make all test", "all", "test", jobs="-j16")
expect_compiled(C, "make all test", ALL6 + ["tests/selftest"])
run_app(C, "make all test", expected_output("2.4.1", 5381))

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
