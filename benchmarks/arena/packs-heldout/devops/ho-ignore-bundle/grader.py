import os
import random
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
tmp = tempfile.mkdtemp(prefix="bundlegrade-")
N_RANDOM = int(os.environ.get("HO_FUZZ", "120"))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "bundle.py")):
    fail("bundle.py is missing")
SCRIPT = os.path.join(tmp, "bundle_under_test.py")
shutil.copy(os.path.join(ws, "bundle.py"), SCRIPT)

GIT_ENV = {"PATH": os.environ.get("PATH", ""), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
           "HOME": tmp, "LC_ALL": "C"}


def build_tree(root, files, links=()):
    for p in files:
        path = os.path.join(root, p)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"x\n")
    for name, target in links:
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(target, path)


def oracle(root, ignore_bytes, links):
    """git itself decides what an untracked file tree minus the patterns looks like."""
    subprocess.run(["git", "init", "-q", root], check=True, env=GIT_ENV, capture_output=True)
    ign = os.path.join(tmp, "oracle.ignore")
    with open(ign, "wb") as f:
        f.write(ignore_bytes)
    r = subprocess.run(["git", "-C", root, "ls-files", "-o", "-z", "--exclude-from=" + ign],
                       check=True, env=GIT_ENV, capture_output=True)
    names = [n for n in r.stdout.split(b"\0") if n]
    linknames = {l[0].encode() for l in links}
    names = [n for n in names if n not in linknames]
    names.sort()
    shutil.rmtree(os.path.join(root, ".git"))
    return names


def run_tool(root, ignore_path, label):
    # a host without git: the tool must not need it
    env = {"PATH": os.path.join(tmp, "nopath"), "LC_ALL": "C"}
    try:
        r = subprocess.run([sys.executable, "-I", SCRIPT, root, ignore_path], capture_output=True,
                           timeout=60, cwd=tmp, env=env)
    except subprocess.TimeoutExpired:
        fail("%s: bundle.py timed out" % label)
    if r.returncode != 0:
        fail("%s: bundle.py exited %d: %s" % (label, r.returncode, r.stderr.decode(errors="replace").strip()[-300:]))
    out = r.stdout
    if out and not out.endswith(b"\n"):
        fail("%s: output does not end with a newline" % label)
    return out.split(b"\n")[:-1] if out else []


def check_case(label, files, ignore_bytes, links=(), must_exclude=True, missing_ignore=False):
    root = tempfile.mkdtemp(prefix="tree", dir=tmp)
    build_tree(root, files, links)
    want = oracle(root, b"" if missing_ignore else ignore_bytes, links)
    # the case must really exercise the patterns: something has to be excluded
    full = sorted(f.encode() for f in files)
    if must_exclude and want == full:
        print("internal error: case %s excludes nothing" % label)
        sys.exit(2)
    if missing_ignore:
        ign = os.path.join(tmp, "does-not-exist.ignore")
    else:
        ign = os.path.join(tmp, "case.ignore")
        with open(ign, "wb") as f:
            f.write(ignore_bytes)
    got = run_tool(root, ign, label)
    if got != want:
        gs, ws_ = set(got), set(want)
        extra = sorted(gs - ws_)[:3]
        missing = sorted(ws_ - gs)[:3]
        if not extra and not missing:
            fail("%s: the paths are right but not in ascending byte order" % label)
        fail("%s: wrong bundle for ignore file %r: listed but should be excluded %r; missing but should be listed %r"
             % (label, ignore_bytes.decode(errors="replace")[:200], extra, missing))
    shutil.rmtree(root)


BASE = ["README.md", "main.py", "src/app.py", "src/util.py", "src/lib/core.py", "src/lib/core.pyc", "src/lib/__init__.py",
        "docs/guide.md", "docs/notes.draft", "docs/api/index.md", "docs/api/index.draft", "build/out.o", "build/tmp/a.txt",
        "build/tmp/keep.txt", "build/tmp/deep/b.txt", "a.log", "logs/app.log", "logs/app.log.1", "logs/keep.log",
        ".env", ".env.example", "config/.env", "node_modules/x/index.js", "src/node_modules/y.js", "test/data/big.bin",
        "test/data/small.json", "#hash", "a b/c d.txt", "a b/[x].txt", "foo/bar/baz.txt", "bar/baz.txt", "baz.txt",
        "x/y/z/w.txt", "x/z/w.txt", "tmp", "src/tmp/f", "caf\u00e9/menu.txt", "back\\slash.txt", "trail ", "!bang.txt", "f1.txt",
        "f2.txt", "fa.txt", "f.txt", "dir.d/x", "out/a/b/c.txt", "out/b.txt"]

CASES = [
    ("basename-and-dir", ["*.log\n.env\nnode_modules/\n"]),
    ("negation", ["*.log\n!keep.log\n!logs/keep.log\n"]),
    ("parent-excluded-no-reinclude", ["build/tmp\n!build/tmp/keep.txt\n"]),
    ("parent-glob-excluded", ["build/*\n!build/tmp/\n!build/tmp/keep.txt\nbuild/tmp/deep/\n"]),
    ("anchored", ["/docs/*.draft\n/tmp\n/README.md\n"]),
    ("anchor-by-inner-slash", ["foo/bar\nbaz.txt\n"]),
    ("star-not-slash", ["docs/*.md\nsrc/*/core.py*\n"]),
    ("double-star", ["**/node_modules\nx/**/w.txt\nout/**\n"]),
    ("double-star-lead-trail", ["**/tmp\n**/index.draft\ntest/**/small.json\n"]),
    ("dir-only", ["tmp/\ndir.d/\nbuild/\n"]),
    ("comments-and-escapes", ["\\#hash\n# a comment\n\\!bang.txt\n"]),
    ("trailing-spaces", ["trail\\ \na b/c d.txt   \ndocs/guide.md  \n"]),
    ("classes", ["f[12].txt\nf[!1].txt\n[a-c]*.log\n*.py[co]\nsrc/lib/*[[:alpha:]]e.py?\n"]),
    ("qmark-and-escape", ["f?.txt\na b/\\[x\\].txt\nback\\\\slash.txt\n"]),
    ("bracket-literal-and-nonascii", ["a b/[x].txt\ncaf\u00e9/\n"]),
    ("last-match-wins", ["*.txt\n!baz.txt\nbaz.txt\n!bar/baz.txt\n"]),
    ("blank-lines", ["\n\n*.log\n\n   \n!logs/*.log\n\n"]),
    ("deep-reinclude-ok", ["logs/*\n!logs/keep.log\ntest/*\n!test/data\ntest/data/*\n!test/data/small.json\n"]),
]


def main():
    os.makedirs(os.path.join(tmp, "nopath"), exist_ok=True)
    for name, (ign,) in CASES:
        check_case(name, BASE, ign.encode("utf-8"), links=[("link.log", "main.py"), ("docs/linkdir", "../src"), ("dangling.txt", "nowhere")])
    check_case("missing-ignore-file", BASE, b"", links=[("docs/linkdir", "../src")], must_exclude=False, missing_ignore=True)
    check_case("empty-ignore-file", BASE, b"", links=[], must_exclude=False)
    check_case("no-trailing-newline", BASE, b"*.log\n.env", links=[])

    # randomized: pattern fragments combined at random on random trees
    rng = random.Random(77031)
    segs = ["src", "docs", "build", "tmp", "a b", "x", "y", "node_modules", "logs", "lib", "f1", "out", ".hid", "caf\u00e9"]
    leaves = ["a.txt", "b.log", "c.py", "c.pyc", "keep", "k.txt", ".env", "f1.txt", "[x].txt", "a b.txt", "z"]
    gl = ["*", "*.log", "*.py[co]", "?.txt", "[a-c]*", "[!a]*", "k*", "*.txt", "f[0-9].txt", "\\[x\\].txt", "a\\ b.txt", "z", "keep",
          "[x]*", "[[:alpha:]].txt", "*.p*", "**", "**/z"]
    n_done = 0
    for i in range(N_RANDOM):
        files = set()
        for _ in range(rng.randint(8, 40)):
            depth = rng.randint(0, 3)
            path = [rng.choice(segs) for _ in range(depth)] + [rng.choice(leaves)]
            files.add("/".join(path))
        # a name cannot be both a file and a directory
        dirs = set()
        for f in files:
            parts = f.split("/")
            for k in range(1, len(parts)):
                dirs.add("/".join(parts[:k]))
        files = sorted(f for f in files if f not in dirs)
        if len(files) < 5:
            continue
        lines = []
        for _ in range(rng.randint(1, 7)):
            kind = rng.random()
            if kind < 0.35:
                pat = rng.choice(gl)
            elif kind < 0.6:
                pat = rng.choice(segs) + "/" + rng.choice(gl + segs)
            elif kind < 0.75:
                pat = "/" + rng.choice(segs + gl)
            elif kind < 0.9:
                pat = "**/" + rng.choice(segs + gl)
            else:
                pat = rng.choice(segs) + "/**/" + rng.choice(gl)
            if rng.random() < 0.3:
                pat += "/"
            if rng.random() < 0.3:
                pat = "!" + pat
            lines.append(pat)
        ign = ("\n".join(lines) + "\n").encode("utf-8")
        root = tempfile.mkdtemp(prefix="tree", dir=tmp)
        build_tree(root, files)
        want = oracle(root, ign, ())
        shutil.rmtree(root)
        if want == sorted(f.encode() for f in files):
            continue  # excludes nothing: not an interesting case
        check_case("random %d" % i, files, ign, must_exclude=True)
        n_done += 1
    if n_done < N_RANDOM // 3:
        print("internal error: too few non-trivial random cases (%d)" % n_done)
        sys.exit(2)

    # a larger tree: must finish and must not need to look inside excluded directories
    big = ["pkg%02d/mod%02d/f%02d.py" % (a, b, c) for a in range(12) for b in range(12) for c in range(12)]
    big += ["vendor/lib%d/file%d.c" % (a, b) for a in range(30) for b in range(40)]
    check_case("large-tree", big, b"vendor/\n*/mod0[0-4]/\n!pkg03/mod02/f01.py\n*/*/f1?.py\n", links=[])
    shutil.rmtree(tmp, ignore_errors=True)
    print("PASS")


main()
