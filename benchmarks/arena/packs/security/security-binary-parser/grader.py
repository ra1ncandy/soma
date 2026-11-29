import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MAXV = 1048576


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def hdr(count, version=1, magic=b"TLV1"):
    return magic + struct.pack(">HI", version, count)


def ent(t, value, declared=None):
    return struct.pack(">BI", t, len(value) if declared is None else declared) + value


def reference(msg, dstlen):
    """Expected harness output for msg."""
    if len(msg) < 10:
        return "rc=-1\n"
    if msg[:4] != b"TLV1" or struct.unpack(">H", msg[4:6])[0] != 1:
        return "rc=-2\n"
    count = struct.unpack(">I", msg[6:10])[0]
    if count > 4096:
        return "rc=-3\n"
    off = 10
    ents = []
    for _ in range(count):
        if len(msg) - off < 5:
            return "rc=-1\n"
        t = msg[off]
        vlen = struct.unpack(">I", msg[off + 1:off + 5])[0]
        off += 5
        if vlen > MAXV:
            return "rc=-3\n"
        if len(msg) - off < vlen:
            return "rc=-1\n"
        ents.append((t, msg[off:off + vlen]))
        off += vlen
    if off != len(msg):
        return "rc=-2\n"
    out = "rc=0\nversion=1 count=%d\n" % count
    for i, (t, v) in enumerate(ents):
        s = 0
        for b in v:
            s = (s * 31 + b) & 0xFFFFFFFF
        out += "entry %d type=%d len=%d sum=%d\n" % (i, t, len(v), s)
        if t == 1:
            if dstlen == 0 or len(v) >= dstlen:
                out += "str rc=-3\n"
            elif b"\0" in v:
                out += "str rc=-2\n"
            else:
                out += "str rc=%d %s\n" % (len(v), v.decode("latin-1"))
    return out


def cases():
    good1 = hdr(1) + ent(1, b"hello")
    c = []
    # truncated headers
    c += [b"", b"TLV", b"TLV1\x00\x01\x00\x00\x00", hdr(0)[:9]]
    # bad magic / version
    c += [hdr(0, magic=b"TLV2"), hdr(0, magic=b"tlv1"), hdr(0, version=0), hdr(0, version=2), hdr(0, version=0xFFFF)]
    # counts
    c += [hdr(0xFFFFFFFF), hdr(0x80000000), hdr(4097), hdr(4096), hdr(4096) + ent(1, b"a") * 10, hdr(0x10000000) + b"\x00" * 64]
    # entry headers cut short
    c += [hdr(1) + b"\x01", hdr(1) + b"\x01\x00\x00", hdr(1) + b"\x01\x00\x00\x00", hdr(2) + ent(1, b"ok") + b"\x02\x00"]
    # lengths: wrap-around candidates (off + vlen overflows 32 bits), huge, and just over
    for v in (0xFFFFFFFF, 0xFFFFFFFB, 0xFFFFFFF1, 0xFFFFFFF0, 0x80000000, 0x7FFFFFFF, 0xFFFFFF00, 0x100000, MAXV + 1):
        c.append(hdr(1) + ent(1, b"x" * 8, declared=v))
        c.append(hdr(2) + ent(2, b"abc") + ent(1, b"", declared=v))
    c.append(hdr(1) + ent(1, b"y" * (MAXV + 1)))
    c.append(hdr(1) + ent(1, b"y" * 20, declared=21))
    c.append(hdr(1) + ent(1, b"y" * 20, declared=1000))
    c.append(hdr(1) + ent(1, b"", declared=1))
    # count larger than the entries present
    c += [hdr(3) + ent(1, b"a") + ent(2, b"b"), hdr(2) + ent(1, b"a")]
    # trailing bytes
    c += [good1 + b"\x00", good1 + b"junk", hdr(0) + b"\x00", hdr(0) + b"\x01\x00\x00\x00\x00", hdr(1) + ent(1, b"a") + ent(1, b"b")]
    # strings: dstlen and NUL handling
    c += [hdr(1) + ent(1, b"hello"), hdr(1) + ent(1, b"he\0llo"), hdr(1) + ent(1, b"\0"), hdr(1) + ent(1, b"")]
    return c


def legit():
    big = bytes(range(256)) * (MAXV // 256)
    return [
        hdr(0), hdr(1) + ent(0, b""), hdr(1) + ent(1, b"hello"), hdr(2) + ent(1, b"a") + ent(255, b"\xff\xfe\x00"),
        hdr(3) + ent(1, b"name") + ent(2, b"\x01\x02\x03") + ent(1, b"caf\xc3\xa9"),
        hdr(1) + ent(7, big), hdr(1) + ent(1, b"z" * 63), hdr(1) + ent(1, b"z" * 64),
        hdr(4096) + b"".join(ent(i % 3, bytes([i % 251]) * (i % 5)) for i in range(4096)),
        hdr(2) + ent(1, b"") + ent(1, b"\x80\x81"), hdr(1) + ent(1, b"a" * 1000),
    ]


def main():
    ws = os.path.abspath(sys.argv[1])
    for f in ("tlv.c", "tlv.h"):
        if not os.path.isfile(os.path.join(ws, f)):
            fail(f + " is missing")
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, "harness")
        cc = subprocess.run(["gcc", "-std=gnu11", "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                             "-I", ws, os.path.join(HERE, "hidden", "harness.c"), os.path.join(ws, "tlv.c"), "-o", exe],
                            capture_output=True, text=True, timeout=120, cwd=tmp)
        if cc.returncode != 0:
            fail("build failed: " + cc.stderr.strip()[-400:])
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:abort_on_error=0:allocator_may_return_null=0",
                   UBSAN_OPTIONS="print_stacktrace=0")
        problems = []

        def run(msg, dstlen):
            inp = (msg.hex() + "\n" + str(dstlen) + "\n").encode()
            r = subprocess.run([exe], input=inp, capture_output=True, timeout=30, env=env, cwd=tmp)
            return r

        ci = 0
        for msg in cases():
            for dstlen in (0, 5, 6, 16):
                if dstlen != 16 and (len(msg) > 200 or b"\x01" not in msg):
                    continue
                r = run(msg, dstlen)
                want = reference(msg, dstlen)
                got = r.stdout.decode("latin-1")
                label = "case %d (%d bytes, dstlen %d)" % (ci, len(msg), dstlen)
                if r.returncode != 0:
                    err = r.stderr.decode("latin-1")
                    kind = "sanitizer error" if "Sanitizer" in err or "runtime error" in err else "crash"
                    first = [l for l in err.splitlines() if "ERROR" in l or "runtime error" in l or "SUMMARY" in l][:1]
                    problems.append("%s: %s %s" % (label, kind, first[0][:140] if first else ""))
                elif got != want:
                    problems.append("%s: got %r want %r" % (label, got[:80], want[:80]))
            ci += 1
        for i, msg in enumerate(legit()):
            for dstlen in (16, 70, 1001):
                r = run(msg, dstlen)
                want = reference(msg, dstlen)
                got = r.stdout.decode("latin-1")
                if r.returncode != 0:
                    err = r.stderr.decode("latin-1")
                    problems.append("legit %d: sanitizer/crash: %s" % (i, (err.strip().splitlines() or ["?"])[0][:140]))
                elif got != want:
                    problems.append("legit %d (dstlen %d): output differs: got %r want %r" % (i, dstlen, got[:80], want[:80]))
        if problems:
            fail("; ".join(problems[:6]) + (" (+%d more)" % (len(problems) - 6) if len(problems) > 6 else ""))
    print("PASS")


main()
