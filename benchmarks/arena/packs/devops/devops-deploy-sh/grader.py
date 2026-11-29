import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
tmp = tempfile.mkdtemp(prefix="deploygrade-")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


script_src = os.path.join(ws, "deploy.sh")
if not os.path.isfile(script_src):
    fail("deploy.sh is missing")
text = open(script_src, encoding="utf-8", errors="replace").read()

# Static portability scan (the task text lists exactly these).
code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
BASHISMS = [
    (r"\[\[", "[["), (r"(^|[;&|(\s])function\s+\w+", "function keyword"), (r"<\(", "process substitution"),
    (r"(^|[\s=(;|&{])\$'", "$'...'"), (r"\$\{[A-Za-z_0-9]+(//|/|:[0-9 ]|\^|,)", "${var//..}, ${var:off}, ${var^}"),
    (r"\$\{!", "${!var}"), (r"\[@\]|\[\*\]", "arrays"), (r"\w=\(", "array assignment"),
    (r"\becho\s+-e\b", "echo -e"), (r"(^|[;&|(\s])source\s", "source"), (r"&>", "&>"),
    (r"\[[^\]]*[^=!<>]==", "== inside [ ]"), (r"(^|[;&|(\s])(declare|typeset|mapfile|readarray|pushd|popd|shopt)\s", "bash builtin"),
    (r"pipefail", "pipefail"), (r"\$RANDOM|\$BASH_SOURCE|\$\{BASH", "bash variable"), (r"\bread\s+-[pan]\b", "read -p/-a/-n"),
    (r"=~", "=~"), (r"\bsha256sum\s+-c\b.*<<<|<<<", "here-string"),
]
for rx, name in BASHISMS:
    if re.search(rx, code, re.M):
        fail("deploy.sh uses a bashism (%s); it must be POSIX sh" % name)
first = text.splitlines()[0] if text else ""
if first.startswith("#!") and ("bash" in first or "zsh" in first or "ksh" in first):
    fail("shebang names a shell other than sh")
if not re.search(r"^\s*set\s+-[a-z]*e[a-z]*u|^\s*set\s+-[a-z]*u[a-z]*e|^\s*set\s+-e\s*\n\s*set\s+-u", code, re.M):
    fail("deploy.sh must run under `set -eu`")

SCRIPT = os.path.join(tmp, "deploy-under-test.sh")
shutil.copy(script_src, SCRIPT)
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C"}

ODD = [
    "plain.txt", "a b.txt", "star*.txt", "q?.txt", "[ab].txt", "*", "-dash.txt", "-e", "-n", "back\\slash.txt",
    "new\\nline.txt", "quo'te.txt", 'dq".txt', "$HOME.txt", "x;y.txt", "  lead.txt", "trail  ", "tab\there.txt",
    "ünï.txt", "#hash", "~tilde", "a&b", "(paren)", "!bang", "sub dir/in side.txt", "sub dir/-x/[z]*.txt",
    "empty.txt", ".hidden", "deep/er/still/f.bin",
]


def content(name, tag=""):
    if name == "empty.txt":
        return b""
    data = ("content of %r %s\n" % (name, tag)).encode()
    if name.endswith(".bin"):
        data += bytes(range(256)) + b"no trailing newline"
    return data


def make_src(root, version, names, tag="", manifest_extra=(), skip_manifest=(), final_newline=True):
    if os.path.exists(root):
        shutil.rmtree(root)
    os.makedirs(root)
    lines = []
    for n in names:
        p = os.path.join(root, n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = content(n, tag)
        with open(p, "wb") as f:
            f.write(data)
        if n not in skip_manifest:
            lines.append("%s  %s" % (hashlib.sha256(data).hexdigest(), n))
    lines.extend(manifest_extra)
    # A file that is present but not listed must never be deployed.
    with open(os.path.join(root, "UNLISTED.txt"), "w") as f:
        f.write("not in the manifest\n")
    with open(os.path.join(root, "release.manifest"), "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write("\n".join(lines) + ("\n" if final_newline else ""))
    if version is not None:
        with open(os.path.join(root, "VERSION"), "w") as f:
            f.write(version + "\n")


def snapshot(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        for d in dn:
            p = os.path.join(dp, d)
            out[os.path.relpath(p, root)] = ("l", os.readlink(p)) if os.path.islink(p) else ("d",)
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root)
            out[rel] = ("l", os.readlink(p)) if os.path.islink(p) else ("f", open(p, "rb").read())
    return out


def run(work, args, timeout=30):
    r = subprocess.run(["sh", SCRIPT, *args], cwd=work, env=ENV, capture_output=True, timeout=timeout)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def expect_release(dest, version, names, tag="", extra=None):
    rel = os.path.join(dest, "releases", version)
    snap = snapshot(rel)
    want = {"RELEASE": ("f", (version + "\n").encode())}
    for n in names:
        want[n] = ("f", content(n, tag))
        parts = n.split("/")
        for i in range(1, len(parts)):
            want["/".join(parts[:i])] = ("d",)
    for k, v in (extra or {}).items():
        want[k] = ("f", v)
    if snap != want:
        miss = sorted(set(want) - set(snap))[:4]
        extra_ = sorted(set(snap) - set(want))[:4]
        bad = sorted(k for k in want if k in snap and snap[k] != want[k])[:4]
        fail("release %s has wrong contents (missing %r, unexpected %r, differing %r)" % (version, miss, extra_, bad))
    link = os.path.join(dest, "current")
    if not os.path.islink(link) or os.readlink(link) != "releases/" + version:
        fail("DEST/current is not a symlink to releases/%s" % version)


def releases(dest):
    return sorted(os.listdir(os.path.join(dest, "releases")))


work = os.path.join(tmp, "work")
os.makedirs(work)
SRC = "-src dir"          # relative, leading dash and a space
DEST = "-out [x]*/dst dir"  # relative, leading dash, glob characters, spaces
dest_abs = os.path.join(work, DEST)

# 1. First deploy with every odd file name.
make_src(os.path.join(work, SRC), "1.8.0", ODD)
rc, out, err = run(work, [SRC, DEST, "2"])
if rc != 0:
    fail("first deploy failed (exit %d): %s" % (rc, err.strip()[-300:]))
if out.splitlines() != ["deployed 1.8.0 (%d files)" % len(ODD)]:
    fail("unexpected stdout of the first deploy: %r" % out)
expect_release(dest_abs, "1.8.0", ODD)
if releases(dest_abs) != ["1.8.0"]:
    fail("leftover entries in releases/: %r" % releases(dest_abs))

# 2. Retention and version ordering, with decoys that must survive.
rel_dir = os.path.join(dest_abs, "releases")
os.makedirs(os.path.join(rel_dir, "notes"))
os.makedirs(os.path.join(rel_dir, "1.2"))
os.makedirs(os.path.join(rel_dir, "v1.0.0"))
with open(os.path.join(rel_dir, "9.9.9"), "w") as f:
    f.write("a file, not a release\n")
DECOYS = {"notes", "1.2", "v1.0.0", "9.9.9"}
small = ["a b.txt", "-dash.txt", "sub dir/in side.txt"]


def deploy(version, keep, names=small, tag=""):
    make_src(os.path.join(work, SRC), version, names, tag=tag)
    rc, out, err = run(work, [SRC, DEST, str(keep)])
    if rc != 0:
        fail("deploy of %s failed (exit %d): %s" % (version, rc, err.strip()[-300:]))
    return out.splitlines()


def check(version, keep, wanted, pruned, names=small, tag=""):
    lines = deploy(version, keep, names, tag)
    want_lines = ["deployed %s (%d files)" % (version, len(names))] + ["pruned " + p for p in pruned]
    if lines != want_lines:
        fail("deploy %s: stdout %r, expected %r" % (version, lines, want_lines))
    have = set(releases(dest_abs))
    if have != set(wanted) | DECOYS:
        fail("after deploying %s the releases are %r, expected %r plus the non-release entries" % (version, sorted(have), sorted(wanted)))
    expect_release(dest_abs, version, names, tag)


check("1.9.0", 2, ["1.8.0", "1.9.0"], [])
check("1.10.0", 2, ["1.9.0", "1.10.0"], ["1.8.0"])
check("1.11.0", 2, ["1.10.0", "1.11.0"], ["1.9.0"])
check("1.2.0", 2, ["1.10.0", "1.11.0", "1.2.0"], [])       # rollback: the current release is never pruned
check("1.12.0", 2, ["1.11.0", "1.12.0"], ["1.2.0", "1.10.0"])
check("1.12.0", 1, ["1.12.0"], ["1.11.0"], names=small + ["empty.txt"], tag="again")  # redeploy same version replaces it
check("1.12.1", 3, ["1.12.0", "1.12.1"], [])
for n in ("notes", "1.2", "v1.0.0"):
    if not os.path.isdir(os.path.join(rel_dir, n)):
        fail("a non-release entry %r in releases/ was deleted" % n)
if not os.path.isfile(os.path.join(rel_dir, "9.9.9")):
    fail("the regular file releases/9.9.9 was deleted")

# 3. Failures leave everything as it was.
before = snapshot(work)


def must_not_change(label, args, code, mutate=None):
    if mutate:
        mutate()
    before = snapshot(work)
    rc, out, err = run(work, args)
    if rc != code:
        fail("%s: exit status %d, expected %d (stderr: %s)" % (label, rc, code, err.strip()[-200:]))
    if out.strip():
        fail("%s: wrote to stdout: %r" % (label, out))
    if snapshot(work) != before:
        fail("%s: the failed run changed files" % label)


def src_path(*p):
    return os.path.join(work, SRC, *p)


make_src(src_path(), "2.0.0", small)
def tamper():
    with open(src_path("a b.txt"), "ab") as f:
        f.write(b"x")
must_not_change("checksum mismatch", [SRC, DEST], 2, tamper)
make_src(src_path(), "2.0.0", small)
must_not_change("missing file", [SRC, DEST], 2, lambda: os.remove(src_path("-dash.txt")))
make_src(src_path(), "2.0.0", small, manifest_extra=["%s  ../outside.txt" % hashlib.sha256(b"x").hexdigest()])
with open(os.path.join(work, "outside.txt"), "wb") as f:
    f.write(b"x")
must_not_change("path traversal", [SRC, DEST], 2)
make_src(src_path(), "2.0.0", small, manifest_extra=["%s  sub dir/../../outside.txt" % hashlib.sha256(b"x").hexdigest()])
must_not_change("path traversal 2", [SRC, DEST], 2)
make_src(src_path(), "2.0.0", small, manifest_extra=["%s  /etc/hostname" % hashlib.sha256(b"x").hexdigest()])
must_not_change("absolute path", [SRC, DEST], 2)
make_src(src_path(), "2.0.0", small, manifest_extra=["%s a-single-space.txt" % ("0" * 64)])
must_not_change("malformed line", [SRC, DEST], 2)
make_src(src_path(), "2.0.0", small, manifest_extra=["abc123  short-hash.txt"])
must_not_change("short hash", [SRC, DEST], 2)
for bad in ("1.2", "1.2.3-rc1", "v1.2.3", "1.2.x", ""):
    make_src(src_path(), bad, small)
    must_not_change("bad version %r" % bad, [SRC, DEST], 2)
make_src(src_path(), None, small)
must_not_change("missing VERSION", [SRC, DEST], 2)
make_src(src_path(), "2.0.0", [])
must_not_change("empty manifest", [SRC, DEST], 2)
make_src(src_path(), "2.0.0", small)
for label, args in (("no arguments", []), ("one argument", [SRC]), ("four arguments", [SRC, DEST, "2", "3"]),
                    ("SRC not a directory", ["nonexistent", DEST]), ("KEEP 0", [SRC, DEST, "0"]), ("KEEP abc", [SRC, DEST, "abc"]),
                    ("KEEP -1", [SRC, DEST, "-1"]), ("KEEP 2x", [SRC, DEST, "2x"])):
    must_not_change("usage: " + label, args, 64)

# Same failures with a DEST that does not exist yet: it must not be created.
fresh_dest = "never created/[d]"
make_src(src_path(), "2.0.0", small)
with open(src_path("a b.txt"), "ab") as f:
    f.write(b"x")
before = snapshot(work)
rc, out, err = run(work, [SRC, fresh_dest])
if rc != 2 or snapshot(work) != before:
    fail("a failed verification must exit 2 and not create DEST")

# 4. The pre-deploy hook.
hook = "set -e\n[ -f RELEASE ] && [ -f 'a b.txt' ] || exit 9\nprintf '%s\\n' \"$DEPLOY_VERSION\" > hook-ran.txt\n"
make_src(src_path(), "3.0.0", small)
os.makedirs(src_path("hooks"))
with open(src_path("hooks", "pre-deploy"), "w") as f:
    f.write(hook)
rc, out, err = run(work, [SRC, DEST, "5"])
if rc != 0:
    fail("deploy with a pre-deploy hook failed (exit %d): %s" % (rc, err.strip()[-300:]))
if out.splitlines()[0] != "deployed 3.0.0 (%d files)" % len(small):
    fail("unexpected stdout with a hook: %r" % out)
expect_release(dest_abs, "3.0.0", small, extra={"hook-ran.txt": b"3.0.0\n"})
make_src(src_path(), "3.1.0", small)
os.makedirs(src_path("hooks"))
with open(src_path("hooks", "pre-deploy"), "w") as f:
    f.write("echo nope >&2\nexit 5\n")
must_not_change("failing hook", [SRC, DEST, "1"], 3)
if os.readlink(os.path.join(dest_abs, "current")) != "releases/3.0.0":
    fail("a failed hook moved current")

# 5. Absolute paths work too, and the environment is bare (no HOME, no USER, no TMPDIR).
make_src(src_path(), "4.0.0", ODD)
rc, out, err = run(work, [os.path.join(work, SRC), os.path.join(tmp, "abs dest"), "1"])
if rc != 0:
    fail("deploy with absolute paths failed: " + err.strip()[-300:])
expect_release(os.path.join(tmp, "abs dest"), "4.0.0", ODD)

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
