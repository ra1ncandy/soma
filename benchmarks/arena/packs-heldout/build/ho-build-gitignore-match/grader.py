import os
import random
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.join(here, "hidden", "oracle.py")

# A case is (name, extra_args, rules_bytes_or_None, stdin_bytes).  rules None = use a missing file.
cases = []


def add(name, rules, paths, v=True, raw_paths=None):
    stdin = raw_paths if raw_paths is not None else "".join(p + "\n" for p in paths).encode("utf-8")
    r = rules.encode("utf-8") if isinstance(rules, str) else rules
    cases.append((name, (["-v"] if v else []), r, stdin))
    if v:
        cases.append((name + " (plain)", [], r, stdin))


TREE = ["a", "a/", "a/b", "a/b/", "a/b/c.o", "a/b/c.c", "a/x.o", "build/", "build/out.o", "build/sub/", "build/sub/f.txt",
        "src/", "src/main.c", "src/main.o", "src/lib/", "src/lib/util.c", "src/lib/util.o", "docs/", "docs/a.md",
        "docs/api/", "docs/api/index.md", "docs/api/index.md.bak", "foo", "foo/", "foo/bar", "x/foo", "x/foo/", "x/foo/y",
        "node_modules/", "node_modules/p/", "node_modules/p/i.js", "keep.txt", "tmp.log", "logs/", "logs/a.log", "logs/b.log",
        "logs/keep.log", ".git/", ".git/config", "a b", "a b/", "a b/c", "café/", "café/menu.txt", "naïve.txt", "!bang", "#hash",
        "[x]", "v1.0/", "v1.0/r.txt", "v2.0/", "v2.0/r.txt"]

# ---- hand-written rule sets -------------------------------------------------------------------
add("basename any depth", "*.o\n", TREE)
add("dir only", "build/\nlogs/\n", TREE)
add("dir only vs file named like dir", "foo/\n", TREE)
add("no slash matches dirs and files", "foo\n", TREE)
add("anchored by leading slash", "/foo\n/build/\n", TREE)
add("anchored by inner slash", "src/lib\ndocs/api/*.md\n", TREE)
add("star does not cross slash", "src/*.c\na/*\n", TREE)
add("negation restores", "*.log\n!keep.log\n", TREE)
add("negation then reignore", "*.log\n!keep.log\nlogs/keep.log\n", TREE)
add("cannot reinclude below ignored dir", "logs/\n!logs/keep.log\n", TREE)
add("reinclude when dir pattern is contents only", "logs/*\n!logs/keep.log\n", TREE)
add("reinclude under unignored dir star", "docs/**\n!docs/api/\n!docs/api/index.md\n", TREE)
add("leading double star", "**/foo\n", TREE)
add("leading double star with dir", "**/foo/y\n", TREE)
add("middle double star", "a/**/c.o\nsrc/**/util.*\n", TREE)
add("middle double star zero dirs", "a/**/x.o\n", TREE)
add("trailing double star", "build/**\n", TREE)
add("trailing double star keeps the dir itself", "docs/**\n", TREE)
add("only double star", "**\n", TREE)
add("only double star negated", "**\n!keep.txt\n!src/\n", TREE)
add("double star glued is a single star", "a**\n**b\nsrc/**.c\n", TREE)
add("triple star", "docs/***/index.md\n", TREE)
add("question mark", "?.o\nsrc/?ain.?\n", TREE)
add("question mark not slash", "a?b\nsrc?main.c\n", TREE)
add("class", "[ab]\ntmp.[lx]og\n", TREE)
add("class range and negation", "[a-c]\n[!a-z]*\nv[^2].0/\n", TREE)
add("class closing bracket first", "[]x[]\n", TREE)
add("class hyphen ends", "[a-]*\n", TREE)
add("class slash cannot match", "src[/]main.c\nsrc/lib[!x]util.c\n", TREE)
add("class escape", "[\\]x]\n\\[x\\]\n", TREE)
add("unterminated class never matches", "[x\nfoo\n", TREE)
add("unterminated class only", "a[\n[a-\n", TREE)
add("trailing backslash never matches", "foo\\\nbuild/\n", TREE)
add("escaped bang and hash", "\\!bang\n\\#hash\n", TREE)
add("comment and blank lines", "# *.o\n\n   \n*.log\n#keep\n", TREE)
add("escaped space", "a\\ b\n", TREE)
add("trailing spaces trimmed", "*.o   \nbuild/ \n", TREE)
add("trailing escaped space kept", "a\\ \n*.log\\ \n", TREE + ["a ", "x.log "])
add("escaped backslash then spaces", "a\\\\  \n", TREE + ["a\\"])
add("tab is not trimmed", "*.o\t\n", TREE + ["q.o\t"])
add("leading space is part of the pattern", " a\n", TREE + [" a"])
add("bang alone and slash alone", "!\n/\n//\n*.o\n", TREE)
add("last rule wins", "*.o\n!*.o\nsrc/*.o\n", TREE)
add("negation of dir-only", "*\n!*/\n!*.c\n", TREE)
add("negated anchored", "*\n!/src/\n!/src/**\n", TREE)
add("everything but one", "/*\n!/keep.txt\n!/src\n", TREE)
add("dir rule hides everything below even with later file rule", "node_modules/\n!node_modules/p/i.js\n!i.js\n", TREE)
add("parent first match decides", "a/\na/b/\n!a/\n", TREE)
add("verbose names the dir rule", "build\n!build/out.o\n*.o\n", TREE)
add("non-ascii", "caf?/\n*é*\nna?ve.txt\n", TREE)
add("non-ascii class", "[é]\ncaf[é]/menu.*\n", TREE)
add("crlf rules", "*.o\r\n!src/main.o\r\nbuild/\r\n", TREE)
add("no trailing newline in rules", "*.o\nbuild/", TREE)
add("empty rules file", "", TREE)
add("only comments", "# a\n#b\n", TREE)
add("case sensitive", "FOO\nBuild/\n*.O\n", TREE)
add("dot patterns", ".*\n!.git/\n", TREE)
add("literal regex chars", "a.b\n(x)\nx+\n^a$\n{a,b}\n", TREE + ["a.b", "axb", "(x)", "xx", "x+", "^a$", "ab"])
add("star in middle", "m*n.?\nsrc/m*.o\n*i*\n", TREE)
add("many stars", "*a*b*c*\n****\n", TREE)
add("double star dir then name", "**/lib/*.o\n", TREE)
add("anchored double star", "/**/util.o\n", TREE)
add("double star slash only start", "**/\n", TREE)

# ---- path validity, input handling -------------------------------------------------------------------
add("invalid paths", "*.o\n", ["/abs", "a//b", "./a", "a/./b", "../a", "a/..", "a/../b", ".", "..", "x.o", "a/", "a//", "//", "ok.o", "...", "a/.../b"])
add("invalid trailing", "x\n", ["a/b//", "/", "a/b/", "x"])
add("windows line ends in paths", "*.o\n", [], raw_paths=b"a.o\r\nb.c\r\n")
add("no trailing newline", "*.o\n", [], raw_paths=b"a.o\nb.c")
add("blank lines skipped", "*.o\n", [], raw_paths=b"\n\na.o\n\n\nb.c\n\n")
add("empty stdin", "*.o\n", [], raw_paths=b"")
add("duplicate paths", "*.o\n", ["a.o", "a.o", "b", "b"])
add("deep paths", "d/**/z\nq*\n", ["d/z", "d/1/2/3/4/5/6/z", "d/1/2/z/", "q/w/e/r/t/y", "e/q", "d/1/z/2"])
add("path with spaces", "a b\nc d/\n", ["a b", "a b/c", "x/a b", "c d/", "c d/e", "c d"])

# ---- error handling ----------------------------------------------------------------------------------------------
cases.append(("missing rules file", [], None, b"a\n"))
cases.append(("missing rules file verbose", ["-v"], None, b"a\n"))
USAGE_ARGS = [[], ["-v"], ["a", "b"], ["-v", "-v", "RULES"], ["RULES", "-v"], ["-x", "RULES"], ["-v", "RULES", "extra"], ["--help"], [""]]
for ua in USAGE_ARGS:
    cases.append(("usage %r" % (ua,), ["@ARGS"] + ua, b"*.o\n", b"a.o\n"))

# ---- random rule sets ----------------------------------------------------------------------------------
rng = random.Random(7131)
NAMES = ["a", "b", "foo", "bar", "build", "src", "x.o", "y.o", "x.c", "t1", "lib", "doc", "ab", "a-b", "b.log", "é", "ü.o", "A", "a.b"]
FR = ["a", "b", "foo", "bar", "build", "src", "x", "y", ".o", ".c", "*", "*", "?", "**", "[a-c]", "[!a]", "[^b]", "[ab]", "-", "t1",
      "lib", "doc", "log", "é", "\\*", "\\?", "[*]", "[]a]", " "]


def gen_tree():
    paths = []

    def rec(base, depth):
        for nm in rng.sample(NAMES, rng.randint(2, 5)):
            p = base + nm
            if depth < 3 and rng.random() < 0.5:
                paths.append(p + "/")
                rec(p + "/", depth + 1)
            else:
                paths.append(p)
    rec("", 0)
    return paths


def gen_pat():
    segs = ["".join(rng.choice(FR) for _ in range(rng.randint(1, 3))) for _ in range(rng.randint(1, 4))]
    if rng.random() < 0.3:
        segs[rng.randrange(len(segs))] = "**"
    p = "/".join(segs) if rng.random() < 0.5 else segs[0]
    if rng.random() < 0.2:
        p = "/" + p
    if rng.random() < 0.3:
        p += "/"
    if rng.random() < 0.3:
        p = "!" + p
    if rng.random() < 0.1:
        p += " "
    return p


for k in range(110):
    lines = [gen_pat() for _ in range(rng.randint(1, 7))]
    if rng.random() < 0.3:
        lines.insert(rng.randrange(len(lines) + 1), rng.choice(["# c", "", "   "]))
    nl = "\r\n" if rng.random() < 0.15 else "\n"
    rules = nl.join(lines) + (nl if rng.random() < 0.8 else "")
    tree = gen_tree()
    rng.shuffle(tree)
    cases.append(("random %d" % k, ["-v"] if rng.random() < 0.7 else [], rules.encode("utf-8"),
                  "".join(p + "\n" for p in tree).encode("utf-8")))


# ---- running ------------------------------------------------------------------------------------------------------
def run_one(script, work, case, idx):
    name, args, rules, stdin = case
    rpath = "rules%d.txt" % idx
    if rules is not None:
        with open(os.path.join(work, rpath), "wb") as f:
            f.write(rules)
    full = []
    if args[:1] == ["@ARGS"]:
        full = [a.replace("RULES", rpath) for a in args[1:]]
    else:
        full = args + [rpath if rules is not None else "no-such-rules-file"]
    env = dict(os.environ, LC_ALL="C", LANG="C")
    try:
        r = subprocess.run(["python3", script] + full, cwd=work, input=stdin, capture_output=True, timeout=30, env=env)
    except subprocess.TimeoutExpired:
        return ("timeout", b"", b"")
    return (r.returncode, r.stdout, r.stderr)


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    script = os.path.join(work, "ignorecheck.py")
    if not os.path.exists(script):
        print("FAIL: ignorecheck.py is missing")
        sys.exit(1)
    owork = os.path.join(tmp, "oracle")
    os.makedirs(owork)

    def job(i):
        c = cases[i]
        want = run_one(ORACLE, owork, c, i)
        got = run_one(script, work, c, i)
        if got != want:
            return "%s: exit %s stdout %r stderr %r; expected exit %s stdout %r stderr %r" % (
                c[0], got[0], got[1][:300], got[2][:200], want[0], want[1][:300], want[2][:200])
        return None

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(job, range(len(cases))))

    # diversity guard: the generated cases must exercise both verdicts and negations
    stats = {"ignored": 0, "included": 0, "neg": 0, "invalid": 0}
    for i, c in enumerate(cases):
        if c[0].startswith("random"):
            ow = run_one(ORACLE, owork, c, i)[1].decode("utf-8", "replace")
            for line in ow.splitlines():
                f = line.split("\t")
                stats[f[0]] += 1
                if len(f) > 2 and ":" in f[2] and "!" in f[2].split(":", 1)[1][:1]:
                    stats["neg"] += 1
    assert stats["ignored"] > 200 and stats["included"] > 200 and stats["neg"] > 20, stats
finally:
    shutil.rmtree(tmp, ignore_errors=True)

bad = [r for r in results if r]
if bad:
    print("FAIL: %d of %d cases differ; first: %s" % (len(bad), len(results), bad[0]))
    for b in bad[1:3]:
        print("  also: " + b)
    sys.exit(1)
print("%d cases" % len(results))
print("PASS")
