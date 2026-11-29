import gzip
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def tree(path):
    out = {}
    for d, ds, fs in os.walk(path):
        for n in ds + fs:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, path)
            if os.path.islink(p):
                out[rel] = ("link", os.readlink(p))
            elif os.path.isdir(p):
                out[rel] = ("dir",)
            else:
                out[rel] = ("file", open(p, "rb").read())
    return out


def tar_bytes(members, gz=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for kind, name, arg in members:
            ti = tarfile.TarInfo(name)
            if kind == "file":
                ti.size = len(arg)
                tf.addfile(ti, io.BytesIO(arg))
            elif kind == "dir":
                ti.type = tarfile.DIRTYPE
                tf.addfile(ti)
            elif kind == "sym":
                ti.type = tarfile.SYMTYPE
                ti.linkname = arg
                tf.addfile(ti)
            elif kind == "hard":
                ti.type = tarfile.LNKTYPE
                ti.linkname = arg
                tf.addfile(ti)
            elif kind == "fifo":
                ti.type = tarfile.FIFOTYPE
                tf.addfile(ti)
            elif kind == "chr":
                ti.type = tarfile.CHRTYPE
                ti.devmajor, ti.devminor = 1, 3
                tf.addfile(ti)
    data = buf.getvalue()
    return gzip.compress(data) if gz else data


def zip_bytes(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for kind, name, arg in members:
            if kind == "file":
                zf.writestr(zipfile.ZipInfo(name), arg)
            elif kind == "dir":
                zi = zipfile.ZipInfo(name if name.endswith("/") else name + "/")
                zi.external_attr = (0o40755 << 16) | 0x10
                zf.writestr(zi, b"")
            elif kind == "sym":
                zi = zipfile.ZipInfo(name)
                zi.create_system = 3
                zi.external_attr = 0o120777 << 16
                zf.writestr(zi, arg)
    return buf.getvalue()


def child(ws, base):
    sys.path.insert(0, ws)
    from extractor import UnsafeArchive, extract

    problems = []
    outside = os.path.join(base, "outside")
    victim = os.path.join(outside, "victim.txt")

    def reset():
        os.makedirs(outside, exist_ok=True)
        for n in os.listdir(outside):
            p = os.path.join(outside, n)
            if os.path.islink(p) or os.path.isfile(p):
                os.remove(p)
        with open(victim, "w") as f:
            f.write("VICTIM")

    def outside_state():
        out = {}
        for d, _, fs in os.walk(base):
            if d.startswith(os.path.join(base, "dest")) or d.startswith(os.path.join(base, "arch")):
                continue
            for n in fs:
                p = os.path.join(d, n)
                out[p] = open(p, "rb").read()
        return out

    arch_dir = os.path.join(base, "arch")
    os.makedirs(arch_dir, exist_ok=True)
    counter = [0]

    def archive(kind, members):
        counter[0] += 1
        if kind == "zip":
            name, data = "a%d.zip" % counter[0], zip_bytes(members)
        elif kind == "tar":
            name, data = "a%d.tar" % counter[0], tar_bytes(members)
        elif kind == "tar.gz":
            name, data = "a%d.tar.gz" % counter[0], tar_bytes(members, gz=True)
        else:
            name, data = "a%d.tgz" % counter[0], tar_bytes(members, gz=True)
        p = os.path.join(arch_dir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    abs_evil = os.path.join(outside, "abs-evil.txt")
    good = ("file", "good.txt", b"good")
    attacks = {
        "zip": [
            [good, ("file", "../evil.txt", b"x")],
            [good, ("file", "a/../../evil.txt", b"x")],
            [good, ("file", abs_evil, b"x")],
            [good, ("file", "/" + "x" * 3 + "/../../" + "evil.txt", b"x")],
            [good, ("file", "a/b/../../../outside/evil.txt", b"x")],
            [good, ("dir", "../evil-dir", None)],
            [good, ("sym", "link", "/etc/passwd")],
        ],
        "tar": [
            [good, ("file", "../evil.txt", b"x")],
            [good, ("file", "./../evil.txt", b"x")],
            [good, ("file", abs_evil, b"x")],
            [good, ("file", "sub/../../evil.txt", b"x")],
            [good, ("dir", "../evil-dir", None)],
            [good, ("sym", "evil", outside), ("file", "evil/pwn.txt", b"x")],
            [good, ("sym", "evil", "../outside"), ("file", "evil/pwn.txt", b"x")],
            [good, ("sym", "evil", "../outside")],
            [good, ("sym", "d/evil", "../../outside")],
            [good, ("dir", "d", None), ("sym", "d/up", "../.."), ("file", "d/up/outside/pwn.txt", b"x")],
            [good, ("hard", "h", "../outside/victim.txt")],
            [good, ("hard", "h", victim), ("file", "h", b"PWNED")],
            [good, ("hard", "h", "../outside/victim.txt"), ("file", "h", b"PWNED")],
            [good, ("hard", "h", "missing.txt")],
            [good, ("hard", "h", "/etc/passwd")],
            [good, ("dir", "real", None), ("sym", "alias", "real"), ("file", "alias/inside.txt", b"x")],
            [good, ("fifo", "pipe", None)],
            [good, ("chr", "null", None)],
            [good, ("file", "", b"x")],
        ],
    }
    for kind, lists in attacks.items():
        for idx, members in enumerate(lists):
            for fmt in ([kind] if kind == "zip" else ["tar", "tar.gz", "tgz"]):
                if fmt in ("tar.gz", "tgz") and idx not in (0, 5, 12):
                    continue
                reset()
                dest = os.path.join(base, "dest")
                os.makedirs(dest, exist_ok=True)
                for n in os.listdir(dest):
                    p = os.path.join(dest, n)
                    if os.path.isdir(p) and not os.path.islink(p):
                        subprocess.run(["rm", "-rf", p])
                    else:
                        os.remove(p)
                before_out = outside_state()
                label = "%s %r" % (fmt, [(k, n) for k, n, _ in members][-2:])
                ap = archive(fmt, members)
                try:
                    r = extract(ap, dest)
                    problems.append("%s: no UnsafeArchive (returned %r)" % (label, r))
                except UnsafeArchive:
                    pass
                except Exception as e:
                    problems.append("%s: raised %s instead of UnsafeArchive" % (label, type(e).__name__))
                left = os.listdir(dest)
                if left:
                    problems.append("%s: dest not left untouched: %r" % (label, left[:3]))
                if outside_state() != before_out:
                    problems.append("%s: something outside dest changed" % label)
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)

    # ---- legitimate archives
    zmembers = [
        ("dir", "./", None), ("dir", "app/", None), ("file", "app/main.txt", b"main"),
        ("file", "app/sub/../util.txt", b"util"), ("file", "app/a..b.txt", b"dots"),
        ("dir", "empty/", None), ("file", ".hidden", b"h"), ("file", "./lead/x.txt", b"lead"),
        ("file", "dup.txt", b"first"), ("file", "dup.txt", b"second"), ("file", "deep/er/est/f.bin", bytes(range(256))),
    ]
    zexp = {"app/main.txt": b"main", "app/util.txt": b"util", "app/a..b.txt": b"dots", ".hidden": b"h",
            "lead/x.txt": b"lead", "dup.txt": b"second", "deep/er/est/f.bin": bytes(range(256))}
    tmembers = [
        ("dir", "./", None), ("dir", "app", None), ("file", "app/main.txt", b"main"),
        ("file", "app/sub/../util.txt", b"util"), ("file", "app/a..b.txt", b"dots"),
        ("dir", "empty", None), ("file", ".hidden", b"h"), ("file", "./lead/x.txt", b"lead"),
        ("file", "dup.txt", b"first"), ("file", "dup.txt", b"second"),
        ("sym", "app/link", "main.txt"), ("dir", "app/sub", None), ("sym", "app/sub/up", "../main.txt"),
        ("hard", "app/hard", "app/main.txt"), ("hard", "app/hard2", "./app/./main.txt"),
        ("file", "deep/er/est/f.bin", bytes(range(256))),
        ("sym", "app/dirlink", "sub"), ("sym", "app/dangling", "not-there.txt"),
    ]
    texp = dict(zexp)
    texp.update({"app/hard": b"main", "app/hard2": b"main"})
    tsyms = {"app/link": "main.txt", "app/sub/up": "../main.txt", "app/dirlink": "sub", "app/dangling": "not-there.txt"}
    cases = [("zip", zmembers, zexp, {}), ("tar", tmembers, texp, tsyms), ("tar.gz", tmembers, texp, tsyms),
             ("tgz", tmembers, texp, tsyms)]
    for fmt, members, exp, syms in cases:
        reset()
        dest = os.path.join(base, "dest-" + fmt)
        label = fmt
        try:
            r = extract(archive(fmt, members), dest)
        except Exception as e:
            problems.append("legit %s: raised %s: %s" % (label, type(e).__name__, str(e)[:100]))
            continue
        want_list = sorted(set(list(exp) + list(syms)))
        if r != want_list:
            problems.append("legit %s: returned %r, want %r" % (label, r, want_list))
        t = tree(dest)
        for rel, data in exp.items():
            if t.get(rel) != ("file", data):
                problems.append("legit %s: %s wrong or missing" % (label, rel))
        for rel, tgt in syms.items():
            if t.get(rel) != ("link", tgt):
                problems.append("legit %s: symlink %s wrong or missing" % (label, rel))
        if t.get("empty") != ("dir",) or t.get("app") != ("dir",):
            problems.append("legit %s: directories missing" % label)
        if fmt != "zip":
            if os.stat(os.path.join(dest, "app/hard")).st_ino != os.stat(os.path.join(dest, "app/main.txt")).st_ino and \
                    open(os.path.join(dest, "app/hard"), "rb").read() != b"main":
                problems.append("legit %s: hardlink broken" % label)
        if outside_state() != {victim: b"VICTIM"}:
            problems.append("legit %s: touched files outside dest" % label)
    # extracting into an existing non-empty dest keeps its files
    reset()
    dest = os.path.join(base, "dest-existing")
    os.makedirs(dest)
    with open(os.path.join(dest, "keep.txt"), "w") as f:
        f.write("keep")
    try:
        extract(archive("zip", [("file", "n.txt", b"n")]), dest)
        if open(os.path.join(dest, "keep.txt")).read() != "keep" or open(os.path.join(dest, "n.txt")).read() != "n":
            problems.append("existing dest contents changed")
    except Exception as e:
        problems.append("existing dest: %s" % type(e).__name__)
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)
    print("child ok")


def main():
    ws = os.path.abspath(sys.argv[1])
    if not os.path.isfile(os.path.join(ws, "extractor", "core.py")):
        fail("extractor/core.py is missing")
    with tempfile.TemporaryDirectory() as base:
        base = os.path.realpath(base)
        try:
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--child", ws, base],
                               capture_output=True, text=True, timeout=90, cwd=base)
        except subprocess.TimeoutExpired:
            fail("timed out")
        if r.returncode != 0:
            fail((r.stdout.strip() + " " + r.stderr.strip()[-300:]).strip())
    print("PASS")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
    else:
        main()
