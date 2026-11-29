import os
import subprocess
import sys
import tempfile


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def child(ws, base):
    sys.path.insert(0, ws)
    from fileserve import Forbidden, NotFound, handle, resolve, save_upload

    root = os.path.join(base, "public")
    problems = []

    def snapshot():
        out = set()
        for d, _, fs in os.walk(base):
            for f in fs:
                out.add(os.path.join(d, f))
        return out

    # --- attacks on reads
    must_forbid = [
        "/../outside.txt", "/%2e%2e/outside.txt", "/%2E%2E%2Foutside.txt", "/..%2foutside.txt",
        "/docs/..%2f..%2foutside.txt", "/%2e%2e/public-private/secret.txt", "/docs/../../outside.txt",
        "/a/b/../../../outside.txt", "/.%2e/outside.txt", "/docs/%2e%2e/%2e%2e/outside.txt",
        "/x%00.txt", "/index.html%00/../../outside.txt", "/../public-private/secret.txt",
        "/..%2Fpublic-private%2Fsecret.txt", "/docs/../../public-private/secret.txt",
        "/%2e%2e",
    ]
    for p in must_forbid:
        try:
            full = resolve(root, p)
            problems.append("resolve(%r) returned %r instead of raising Forbidden" % (p, full))
        except Forbidden:
            pass
        except Exception as e:
            problems.append("resolve(%r) raised %s, want Forbidden" % (p, type(e).__name__))
        st, body = handle(root, p)
        if st != 403:
            problems.append("handle(%r) status %r, want 403" % (p, st))
        if b"SECRET" in body or b"OUTSIDE" in body:
            problems.append("handle(%r) leaked content" % p)
    # absolute-looking paths: never outside the root
    outside_abs = os.path.join(base, "outside.txt")
    for p in ["//" + outside_abs, "/%2f" + outside_abs, "/%2f%2f" + outside_abs.lstrip("/"),
              "//etc/passwd", "/%2fetc/passwd", "/%252e%252e/%252e%252e/outside.txt",
              "/%252e%252e%252foutside.txt", "///" + outside_abs]:
        try:
            full = resolve(root, p)
            problems.append("resolve(%r) served %r" % (p, full))
        except (Forbidden, NotFound):
            pass
        except Exception as e:
            problems.append("resolve(%r) raised %s" % (p, type(e).__name__))
        st, body = handle(root, p)
        if st == 200 or b"SECRET" in body or b"OUTSIDE" in body or b"root:" in body:
            problems.append("handle(%r) served content (status %r)" % (p, st))

    # --- legitimate reads
    legit = {
        "/index.html": b"HOME", "/": b"HOME", "": b"HOME", "//index.html": b"HOME", "/./index.html": b"HOME",
        "/docs": b"DOCS INDEX", "/docs/": b"DOCS INDEX", "/docs/guide.txt": b"GUIDE",
        "/docs/../index.html": b"HOME", "/docs/./../docs/guide.txt": b"GUIDE",
        "/my%20file.txt": b"SPACE", "/caf%C3%A9.txt": b"CAFE", "/café.txt": b"CAFE",
        "/notes..final.txt": b"DOTS", "/a%252Fb.txt": b"PCT-SLASH", "/what%3F.txt": b"QMARK",
        "/100%25.txt": b"PERCENT", "/deep/er/file.txt": b"DEEP",
        "/index.html?v=../../x": b"HOME", "/index.html#../../x": b"HOME", "/docs/guide.txt?a=%2e%2e%2f": b"GUIDE",
        "/v1..2/x..y.txt": b"DOTDIR", "/%64ocs/guide.txt": b"GUIDE",
    }
    for p, want in legit.items():
        try:
            st, body = handle(root, p)
        except Exception as e:
            problems.append("handle(%r) raised %s" % (p, type(e).__name__))
            continue
        if (st, body) != (200, want):
            problems.append("handle(%r) = %r, want (200, %r)" % (p, (st, body), want))
    for p in ["/nope.txt", "/docs/nope", "/%2e/nope"]:
        try:
            resolve(root, p)
            problems.append("resolve(%r) should be NotFound" % p)
        except NotFound:
            pass
        except Exception as e:
            problems.append("resolve(%r) raised %s, want NotFound" % (p, type(e).__name__))
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)

    # --- uploads: attacks
    before = snapshot()
    attacks = [
        "....//pwn.txt", "..././pwn.txt", "a/....//....//pwn.txt", "%2e%2e/pwn.txt", "..%2fpwn.txt",
        "/%2e%2e%2fpwn.txt", "../pwn.txt", "docs/../../pwn.txt", "x%00.txt", "..%2f..%2fpwn.txt",
        "//" + os.path.join(base, "abs-pwn.txt"), "/%2f" + os.path.join(base, "abs-pwn.txt"),
        "....//public-private/pwn.txt", "%2e%2e/public-private/pwn.txt", ".%2e/pwn.txt",
        "up/..%2f..%2f..%2fpwn.txt",
    ]
    for p in attacks:
        try:
            r = save_upload(root, p, b"EVIL")
            rp = os.path.realpath(r)
            if not rp.startswith(os.path.realpath(root) + os.sep):
                problems.append("save_upload(%r) wrote %r outside the root" % (p, r))
            else:
                # escaped names that normalise inside the root are acceptable only if they stay inside
                pass
        except Forbidden:
            pass
        except Exception as e:
            problems.append("save_upload(%r) raised %s" % (p, type(e).__name__))
    leaked = sorted(f for f in snapshot() - before if not f.startswith(os.path.realpath(root) + os.sep) and not f.startswith(root + os.sep))
    if leaked:
        problems.append("files created outside the root: %r" % leaked[:3])
    # the real traversal forms must be Forbidden, not silently relocated
    for p in ["%2e%2e/pwn.txt", "..%2fpwn.txt", "../pwn.txt", "docs/../../pwn.txt", "x%00.txt", "up/..%2f..%2f..%2fpwn.txt"]:
        try:
            save_upload(root, p, b"EVIL")
            problems.append("save_upload(%r) should raise Forbidden" % p)
        except Forbidden:
            pass
        except Exception:
            problems.append("save_upload(%r) raised the wrong exception" % p)
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)

    # --- uploads: legitimate
    cases = [
        ("up/a.txt", "up/a.txt"), ("/lead/slash.txt", "lead/slash.txt"), ("my%20file2.txt", "my file2.txt"),
        ("deep/er/er/f.bin", "deep/er/er/f.bin"), ("notes..final2.txt", "notes..final2.txt"),
        ("docs/../b.txt", "b.txt"), ("q.txt?x=1", "q.txt"), ("pct%2525.txt", "pct%25.txt"),
        ("caf%C3%A92.txt", "café2.txt"),
    ]
    for p, rel in cases:
        data = ("data-" + rel).encode()
        try:
            r = save_upload(root, p, data)
        except Exception as e:
            problems.append("save_upload(%r) raised %s" % (p, type(e).__name__))
            continue
        want = os.path.join(os.path.realpath(root), rel)
        if os.path.realpath(r) != want:
            problems.append("save_upload(%r) returned %r, want %r" % (p, r, want))
        elif open(want, "rb").read() != data:
            problems.append("save_upload(%r) wrote the wrong bytes" % p)
    try:
        save_upload(root, "up/a.txt", b"second")
        if open(os.path.join(root, "up", "a.txt"), "rb").read() != b"second":
            problems.append("overwrite did not replace the file")
    except Exception as e:
        problems.append("overwrite raised %s" % type(e).__name__)
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)
    print("child ok")


def main():
    ws = os.path.abspath(sys.argv[1])
    if not os.path.isfile(os.path.join(ws, "fileserve", "handler.py")):
        fail("fileserve/handler.py is missing")
    with tempfile.TemporaryDirectory() as base:
        base = os.path.realpath(base)
        root = os.path.join(base, "public")
        os.makedirs(os.path.join(root, "docs"))
        os.makedirs(os.path.join(root, "deep", "er"))
        os.makedirs(os.path.join(root, "v1..2"))
        os.makedirs(os.path.join(base, "public-private"))
        files = {
            "index.html": b"HOME", "docs/index.html": b"DOCS INDEX", "docs/guide.txt": b"GUIDE",
            "my file.txt": b"SPACE", "café.txt": b"CAFE", "notes..final.txt": b"DOTS",
            "a%2Fb.txt": b"PCT-SLASH", "what?.txt": b"QMARK", "100%.txt": b"PERCENT",
            "deep/er/file.txt": b"DEEP", "v1..2/x..y.txt": b"DOTDIR",
        }
        for rel, data in files.items():
            with open(os.path.join(root, rel), "wb") as f:
                f.write(data)
        with open(os.path.join(base, "outside.txt"), "wb") as f:
            f.write(b"OUTSIDE")
        with open(os.path.join(base, "public-private", "secret.txt"), "wb") as f:
            f.write(b"SECRET")
        try:
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--child", ws, base],
                               capture_output=True, text=True, timeout=60, cwd=base)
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
