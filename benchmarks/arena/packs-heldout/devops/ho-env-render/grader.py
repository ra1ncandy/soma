import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix="envgrade-")
N_RANDOM = int(os.environ.get("HO_FUZZ", "250"))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "envrender.py")):
    fail("envrender.py is missing")
SCRIPT = os.path.join(tmp, "envrender_under_test.py")
shutil.copy(os.path.join(ws, "envrender.py"), SCRIPT)
ORACLE = os.path.join(here, "hidden", "oracle.py")
ENV = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C", "HOME": tmp, "SECRET_FROM_ENV": "leaked", "USER": "leaked"}


def run(script, files, case_dir):
    cmd = [sys.executable, "-I", script] + [os.path.join(case_dir, f) for f in files]
    r = subprocess.run(cmd, capture_output=True, timeout=30, cwd=tmp, env=ENV)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")


def write_case(name, contents):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    for fn, text in contents.items():
        with open(os.path.join(d, fn), "wb") as f:
            f.write(text.encode("utf-8"))
    return d


def check(label, contents, order, want_out=None, want_err=None):
    """want_out: exact expected stdout (str) for success; want_err: 'file:line' expected in stderr (exit 2).
    When neither is given the oracle decides."""
    d = write_case(re.sub(r"\W", "_", label), contents)
    orc, oout, oerr = run(ORACLE, order, d)
    if want_out is not None:
        if orc != 0 or oout.decode() != want_out:
            print("internal error: oracle disagrees with the hand-written expectation for %s: %r" % (label, oout[:200]))
            sys.exit(2)
    if want_err is not None:
        if orc != 2 or want_err not in oerr or oout:
            print("internal error: oracle disagrees with the expected error for %s: %r" % (label, oerr))
            sys.exit(2)
    rc, out, err = run(SCRIPT, order, d)
    if orc == 0:
        if rc != 0:
            fail("%s: exit status %d, expected 0 (stderr: %s)" % (label, rc, err.strip()[-200:]))
        if out != oout:
            gl, wl = out.decode("utf-8", "replace").split("\n"), oout.decode("utf-8", "replace").split("\n")
            i = next((k for k in range(min(len(gl), len(wl))) if gl[k] != wl[k]), min(len(gl), len(wl)))
            fail("%s: output differs at line %d: got %r, expected %r" % (label, i + 1, gl[i:i + 1], wl[i:i + 1]))
    else:
        if rc != 2:
            fail("%s: expected exit status 2 for an invalid input, got %d" % (label, rc))
        if out:
            fail("%s: an invalid input must print nothing on stdout" % label)
        m = re.search(r"(\S+):(\d+): ", oerr)
        want = os.path.join(d, m.group(1).split("/")[-1]) + ":" + m.group(2)
        if want not in err:
            fail("%s: stderr must name the file and line of the problem as %s:LINE (expected %s), got %r" % (
                label, "FILE", want, err.strip()[-200:]))
    return orc


# ---- hand-written cases -------------------------------------------------------------------------
BASE = """# comment line
HOST=example.com
PORT=8080
URL=http://$HOST:${PORT}/x
export TOKEN=abc#def
EMPTY=
DEF=${EMPTY:-fallback}
DEF2=${EMPTY-fallback}
UNSET=${NOPE:-$HOST-${PORT:-1}}
PATHS=${PATHS:-/base}:/extra
  export   SPACED=1
"""
OVER = """PATHS=${PATHS:-/base}:/more
HOST="over ride"
EMPTY=now
DEF3=${EMPTY:?must be set}
"""
check("layers", {"base.env": BASE, "over.env": OVER}, ["base.env", "over.env"],
      want_out="DEF=fallback\nDEF2=''\nDEF3=now\nEMPTY=now\nHOST='over ride'\nPATHS=/base:/extra:/more\nPORT=8080\n"
               "SPACED=1\nTOKEN='abc#def'\nUNSET=example.com-8080\nURL=http://example.com:8080/x\n")
check("layers-reversed-order", {"base.env": BASE, "over.env": OVER}, ["over.env", "base.env"],
      want_out="DEF=fallback\nDEF2=''\nDEF3=now\nEMPTY=''\nHOST=example.com\nPATHS=/base:/more:/extra\nPORT=8080\n"
               "SPACED=1\nTOKEN='abc#def'\nUNSET=example.com-8080\nURL=http://example.com:8080/x\n")

QUOTES = '''A="it's"
B='$HOST literal \\n'
C="line1\\nline2 \\"q\\" \\\\ \\$HOST \\x\\tend"
D="multi
line ${A}"   # trailing comment
E=  spaced out   # a comment
F=a#b
G=\\$HOME
H=cost$
I=$ 5 $9
J='it'   # after single quote
K=
L=${B}${C:-no}
M="#notacomment"
N=a\\b\\\\c
'''
check("quotes", {"q.env": QUOTES}, ["q.env"],
      want_out="A='it'\\''s'\nB='$HOST literal \\n'\n"
               "C='line1\nline2 \"q\" \\ $HOST \\x\tend'\n"
               "D='multi\nline it'\\''s'\nE='spaced out'\nF='a#b'\nG='$HOME'\nH='cost$'\nI='$ 5 $9'\nJ=it\nK=''\n"
               "L='$HOST literal \\nline1\nline2 \"q\" \\ $HOST \\x\tend'\nM='#notacomment'\nN='a\\b\\\\c'\n")

check("crlf-and-no-final-newline", {"c.env": "A=1\r\nB=\"x\r\ny\"\r\nexport C=${A}2\r\nD=last"}, ["c.env"],
      want_out="A=1\nB='x\ny'\nC=12\nD=last\n")
check("sorted-by-bytes", {"s.env": "b=1\nB=2\n_x=3\nA1=4\na=5\n"}, ["s.env"], want_out="A1=4\nB=2\n_x=3\na=5\nb=1\n")
check("nested-defaults", {"n.env": "X=${A:-${B:-${C:-deep}}}\nY=\"${A:-$X-\\}}\"\nZ=${A:-a\\}b}\nA=1\nW=${A:+x}\n"}, ["n.env"],
      want_err="n.env:5")
check("nested-defaults-ok", {"n.env": "X=${A:-${B:-${C:-deep}}}\nY=\"${A:-$X-\\}}\"\nZ=${A:-a\\}b}\nA=1\nW=${A-q}\n"}, ["n.env"],
      want_out="A=1\nW=1\nX=deep\nY='deep-}'\nZ='a}b'\n")
check("self-reference-and-order", {"o.env": "A=$B\nB=1\nC=$B\nB=$B$B\nD=${B}\n"}, ["o.env"],
      want_out="A=''\nB=11\nC=1\nD=11\n")
check("environment-not-consulted", {"e.env": "A=${SECRET_FROM_ENV:-none}\nB=$USER\n"}, ["e.env"], want_out="A=none\nB=''\n")
check("later-file-empty-overrides", {"a.env": "A=1\nB=${A:-d}\n", "b.env": "A=\nC=${A-u}${A:-v}\n"}, ["a.env", "b.env"],
      want_out="A=''\nB=1\nC=v\n")

check("err-unset-required", {"r.env": "A=1\nB=${NOPE:?NOPE is required}\n"}, ["r.env"], want_err="r.env:2")
check("err-required-empty", {"r.env": "A=\nB=${A:?}\n"}, ["r.env"], want_err="r.env:2")
check("err-not-assignment", {"x.env": "A=1\nFOO BAR\nB=2\n"}, ["x.env"], want_err="x.env:2")
check("err-space-before-equals", {"x.env": "A=1\n\nB = 2\n"}, ["x.env"], want_err="x.env:3")
check("err-bad-name", {"x.env": "1A=1\n"}, ["x.env"], want_err="x.env:1")
check("err-unterminated-quote", {"x.env": "A=1\nB=\"abc\nmore\nC=2\n"}, ["x.env"], want_err="x.env:2")
check("err-text-after-quote", {"x.env": "A='x' y\n"}, ["x.env"], want_err="x.env:1")
check("err-unterminated-brace", {"x.env": "A=${B:-x\n"}, ["x.env"], want_err="x.env:1")
check("err-bad-substitution", {"x.env": "A=${1}\n"}, ["x.env"], want_err="x.env:1")
check("err-second-file", {"a.env": "A=1\n", "b.env": "B=2\nbroken\n"}, ["a.env", "b.env"], want_err="b.env:2")
d = write_case("missing", {"a.env": "A=1\n"})
rc, out, err = run(SCRIPT, ["a.env", "nope.env"], d)
if rc != 2 or out:
    fail("a missing input file must give exit status 2 and no stdout (got status %d)" % rc)
rc, out, err = run(SCRIPT, [], d)
if rc != 2:
    fail("no arguments must give exit status 2 (got %d)" % rc)

# ---- randomized files ---------------------------------------------------------------------------
rng = random.Random(5150)
VARS = ["A", "B", "C", "D", "E", "path", "X_1"]
WORDS = ["foo", "a/b", "x y", "it's", "a#b", "100%", "$5", "$", "~", "a=b", "[z]", "q\\w", "tab\there", "", "-", "é"]


def frag_unq(depth=0):
    k = rng.random()
    if k < 0.3:
        return rng.choice(WORDS).replace("\t", " ")
    v = rng.choice(VARS)
    if k < 0.5:
        return "$" + v
    if k < 0.62:
        return "${%s}" % v
    if k < 0.9 and depth < 2:
        op = rng.choice([":-", "-", ":-", "-"])
        word = "".join(frag_in_word(depth + 1) for _ in range(rng.randint(0, 2)))
        return "${%s%s%s}" % (v, op, word)
    if k < 0.94:
        return "\\$" + v
    return "${%s:?need %s}" % (v, v) if rng.random() < 0.3 else "$" + v


def frag_in_word(depth):
    k = rng.random()
    if k < 0.5:
        return rng.choice(["x", "d e", "1", "a#b", "\\}", "-"])
    return frag_unq(depth)


def value(style):
    parts = "".join(frag_unq() for _ in range(rng.randint(1, 3)))
    if style == "u":
        parts = parts.strip()
        if parts.startswith(("'", '"')):
            parts = "_" + parts
        return parts + rng.choice(["", "", "  # note", " #x", "\t# y"])
    if style == "d":
        inner = parts.replace('"', "'")
        if rng.random() < 0.3:
            inner += rng.choice(["\\n", "\\t", "\\\"", "\\\\", "\nnext line", "\\x"])
        return '"' + inner + '"' + rng.choice(["", " # c", "  "])
    inner = parts.replace("'", "") + rng.choice(["", " \\n", "\nline2 $A"])
    return "'" + inner + "'" + rng.choice(["", " # c"])


def make_file(first):
    lines = []
    for _ in range(rng.randint(3, 12)):
        k = rng.random()
        if k < 0.1:
            lines.append("")
        elif k < 0.18:
            lines.append("# " + rng.choice(["note", "A=1", "$B"]))
        else:
            name = rng.choice(VARS)
            lines.append(rng.choice(["", "", "export ", "  export  "]) + name + "=" + value(rng.choice("uuuddds")))
    nl = rng.choice(["\n", "\n", "\r\n"])
    text = nl.join(lines)
    if rng.random() < 0.8:
        text += nl
    return text


ok = 0
nonempty = 0
for i in range(N_RANDOM):
    nfiles = rng.randint(1, 3)
    contents = {"f%d.env" % j: make_file(j == 0) for j in range(nfiles)}
    order = sorted(contents)
    rc = check("random %d" % i, contents, order)
    if rc == 0:
        ok += 1
d = None
if ok < N_RANDOM * 0.5:
    print("internal error: only %d of %d random cases are valid" % (ok, N_RANDOM))
    sys.exit(2)

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
