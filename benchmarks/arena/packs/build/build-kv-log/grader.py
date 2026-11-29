import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor

ws = sys.argv[1]
MAGIC = b"KVL1\n"
USAGE = b"kv: usage: kv DB set KEY VALUE|get KEY|del KEY|list [PREFIX]|batch|stats|compact|verify\n"
MAXV = 1048576


# ---- an independent model of the specification -------------------------------------------------
def u32(n):
    return struct.pack(">I", n)


def rec(payload):
    return u32(len(payload)) + u32(zlib.crc32(payload) & 0xFFFFFFFF) + payload


def enc_set(k, v):
    return b"S" + u32(len(k)) + k + u32(len(v)) + v


def enc_del(k):
    return b"D" + u32(len(k)) + k


def dec_op(b):
    if len(b) < 5 or b[0:1] not in (b"S", b"D"):
        return None
    kl = struct.unpack(">I", b[1:5])[0]
    if 5 + kl > len(b):
        return None
    key = b[5:5 + kl]
    if b[0:1] == b"D":
        return ("D", key, None), b[5 + kl:]
    r = b[5 + kl:]
    if len(r) < 4:
        return None
    vl = struct.unpack(">I", r[:4])[0]
    if 4 + vl > len(r):
        return None
    return ("S", key, r[4:4 + vl]), r[4 + vl:]


def dec_payload(p):
    if not p:
        return None
    if p[0:1] in (b"S", b"D"):
        r = dec_op(p)
        return [r[0]] if r and not r[1] else None
    if p[0:1] == b"B":
        if len(p) < 5:
            return None
        n = struct.unpack(">I", p[1:5])[0]
        rest, ops = p[5:], []
        for _ in range(n):
            r = dec_op(rest)
            if r is None:
                return None
            ops.append(r[0])
            rest = r[1]
        return ops if not rest else None
    return None


class NotKV(Exception):
    pass


def parse(state):
    """-> (dict, records, valid, size, torn)"""
    if state is None:
        return {}, 0, 0, 0, False
    size = len(state)
    if size == 0:
        return {}, 0, 0, 0, False
    if size < 5:
        if MAGIC.startswith(state):
            return {}, 0, 0, size, True
        raise NotKV()
    if state[:5] != MAGIC:
        raise NotKV()
    data, n, off = {}, 0, 5
    while off < size:
        if size - off < 8:
            break
        ln, crc = struct.unpack(">II", state[off:off + 8])
        if ln > size - off - 8:
            break
        p = state[off + 8:off + 8 + ln]
        if zlib.crc32(p) & 0xFFFFFFFF != crc:
            break
        ops = dec_payload(p)
        if ops is None:
            break
        for kind, k, v in ops:
            if kind == "D":
                data.pop(k, None)
            else:
                data[k] = v
        n += 1
        off += 8 + ln
    return data, n, off, size, off < size


def valid_key(k):
    return 1 <= len(k) <= 255 and b"\n" not in k


def write_state(state, parsed, record):
    _d, _n, valid, _size, torn = parsed
    if valid == 0:
        return MAGIC + record
    return (state[:valid] if torn else state) + record


def model(state, args, stdin):
    """-> (stdout, stderr, code, new_state)"""
    def err(msg, code):
        return b"", msg + b"\n", code, state
    if not args:
        return b"", USAGE, 2, state
    cmd, rest = args[0], args[1:]
    counts = {b"set": (2, 2), b"get": (1, 1), b"del": (1, 1), b"list": (0, 1), b"batch": (0, 0), b"stats": (0, 0),
              b"compact": (0, 0), b"verify": (0, 0)}
    if cmd not in counts or not counts[cmd][0] <= len(rest) <= counts[cmd][1]:
        return b"", USAGE, 2, state
    try:
        if cmd == b"set":
            k, v = rest
            if not valid_key(k):
                return err(b"kv: invalid key", 2)
            if v == b"-":
                v = stdin
            if len(v) > MAXV:
                return err(b"kv: value too large", 2)
            p = parse(state)
            return b"", b"", 0, write_state(state, p, rec(enc_set(k, v)))
        if cmd in (b"get", b"del"):
            k = rest[0]
            if not valid_key(k):
                return err(b"kv: invalid key", 2)
            p = parse(state)
            if k not in p[0]:
                return err(b"kv: key not found: " + k, 1)
            if cmd == b"get":
                return p[0][k] + b"\n", b"", 0, state
            return b"", b"", 0, write_state(state, p, rec(enc_del(k)))
        if cmd == b"list":
            pre = rest[0] if rest else b""
            p = parse(state)
            return b"".join(k + b"\n" for k in sorted(p[0]) if k.startswith(pre)), b"", 0, state
        if cmd == b"batch":
            ops = []
            if stdin:
                text = stdin[:-1] if stdin.endswith(b"\n") else stdin
                for i, line in enumerate(text.split(b"\n")):
                    op = None
                    if line.startswith(b"set "):
                        r = line[4:]
                        k, _s, v = r.partition(b" ")
                        if valid_key(k) and len(v) <= MAXV:
                            op = enc_set(k, v)
                    elif line.startswith(b"del "):
                        k = line[4:]
                        if valid_key(k) and b" " not in k:
                            op = enc_del(k)
                    if op is None:
                        return err(b"kv: batch line %d: invalid operation" % (i + 1), 2)
                    ops.append(op)
            p = parse(state)
            if not ops:
                return b"", b"", 0, state
            return b"", b"", 0, write_state(state, p, rec(b"B" + u32(len(ops)) + b"".join(ops)))
        p = parse(state)
        if cmd == b"stats":
            return b"keys=%d records=%d valid=%d size=%d\n" % (len(p[0]), p[1], p[2], p[3]), b"", 0, state
        if cmd == b"verify":
            if p[4]:
                return b"corrupt at offset %d\n" % p[2], b"", 1, state
            return b"ok\n", b"", 0, state
        if cmd == b"compact":
            return b"", b"", 0, MAGIC + b"".join(rec(enc_set(k, p[0][k])) for k in sorted(p[0]))
    except NotKV:
        return err(b"kv: not a kv file", 2)


# ---- scenario machinery -------------------------------------------------------------------------
def C(*args, stdin=b""):
    return ("cmd", [a if isinstance(a, bytes) else a.encode() for a in args], stdin)


def MUT(name, fn):
    return ("mut", name, fn)


def TMP(content):
    return ("tmp", content)


def run_scenario(name, kv, steps):
    d = tempfile.mkdtemp(prefix="kv-")
    try:
        db, tmpf = os.path.join(d, "db"), os.path.join(d, "db.tmp")
        state, tmp = None, None
        for i, step in enumerate(steps):
            if step[0] == "mut":
                state = step[2](state)
                if state is None:
                    if os.path.exists(db):
                        os.remove(db)
                else:
                    with open(db, "wb") as f:
                        f.write(state)
            elif step[0] == "tmp":
                tmp = step[1]
                with open(tmpf, "wb") as f:
                    f.write(tmp)
            else:
                _, args, stdin = step
                out, errm, code, new = model(state, args, stdin)
                try:
                    r = subprocess.run([kv, db] + args, input=stdin, cwd=d, capture_output=True, timeout=30)
                except subprocess.TimeoutExpired:
                    return "%s step %d %r: timed out" % (name, i, args)
                show = [a[:40] for a in args]
                if r.returncode != code:
                    return "%s step %d %r: exit %d, want %d (stderr %r)" % (name, i, show, r.returncode, code, r.stderr[:120])
                if r.stdout != out:
                    return "%s step %d %r: stdout %r, want %r" % (name, i, show, r.stdout[:120], out[:120])
                if r.stderr != errm:
                    return "%s step %d %r: stderr %r, want %r" % (name, i, show, r.stderr[:120], errm[:120])
                actual = open(db, "rb").read() if os.path.exists(db) else None
                if actual != new:
                    return "%s step %d %r: file contents differ after the command (got %s bytes, want %s bytes%s)" % (
                        name, i, show, None if actual is None else len(actual), None if new is None else len(new),
                        "" if actual is None or new is None else ", first difference at byte %d" % next(
                            (j for j in range(min(len(actual), len(new))) if actual[j] != new[j]), min(len(actual), len(new))))
                if args[:1] == [b"compact"]:
                    tmp = None
                actual_tmp = open(tmpf, "rb").read() if os.path.exists(tmpf) else None
                if actual_tmp != tmp:
                    return "%s step %d %r: db.tmp is %s, want %s" % (name, i, show, "absent" if actual_tmp is None else "present/changed",
                                                                  "absent" if tmp is None else "untouched")
                state = new
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def trunc(n):
    return lambda s: s[:len(s) - n]


def append(b):
    return lambda s: (s or b"") + b


def flip(off_from_end):
    def f(s):
        i = len(s) - off_from_end
        return s[:i] + bytes([s[i] ^ 0xFF]) + s[i + 1:]
    return f


def put(b):
    return lambda s: b


def scenarios():
    S = []
    base = [C("set", "alpha", "1"), C("set", "alphabet", "two words"), C("set", "beta", ""), C("set", "alpha", "3"),
            C("set", "été", "café"), C("del", "beta"), C("set", "b", "x y  z")]
    S.append(("basic", base + [C("get", "alpha"), C("get", "alphabet"), C("get", "beta"), C("get", "nope"), C("list"), C("list", "alpha"),
                               C("list", "al"), C("list", ""), C("list", "zzz"), C("stats"), C("verify"), C("del", "beta"), C("del", "nope"),
                               C("stats"), C("get", "été")]))
    allbytes = bytes(range(256))
    S.append(("binary-values", [C("set", "bin", "-", stdin=allbytes), C("get", "bin"), C("set", "nl", "-", stdin=b"a\nb\n"), C("get", "nl"),
                                C("set", "empty", "-", stdin=b""), C("get", "empty"), C("set", "dash", "--"), C("get", "dash"),
                                C("set", "k", "-", stdin=b"x" * 100000), C("stats"), C("list")]))
    S.append(("limits", [C("set", "k", "-", stdin=b"v" * MAXV), C("stats"), C("set", "k2", "-", stdin=b"v" * (MAXV + 1)), C("stats"),
                         C("set", "k" * 255, "ok"), C("set", "k" * 256, "no"), C("set", "", "no"), C("set", "a\nb", "no"),
                         C("get", ""), C("get", "a\nb"), C("del", ""), C("del", "k" * 256), C("get", "k" * 255), C("list", "k" * 255),
                         C("set", "k3", "-", stdin=b"z" * (MAXV + 5)), C("list")]))
    S.append(("usage", [C(), C("x"), C("set"), C("set", "k"), C("set", "k", "v", "w"), C("get"), C("get", "a", "b"), C("del"),
                        C("list", "a", "b"), C("batch", "x"), C("stats", "x"), C("compact", "x"), C("verify", "x"), C("frobnicate"),
                        C("SET", "a", "b"), C("get", "k"), C("stats")]))
    # a database path without a command
    S.append(("usage-2", [("cmd", [], b"")]))
    S.append(("batch", [C("batch", stdin=b""), C("stats"), C("batch", stdin=b"set a 1\nset b hello world  x\nset c\ndel zzz\ndel a\nset a 2"),
                        C("get", "a"), C("get", "b"), C("get", "c"), C("stats"), C("batch", stdin=b"set x 1\nbogus line\nset y 2\n"),
                        C("batch", stdin=b"set x 1\n\nset y 2\n"), C("batch", stdin=b"\n"), C("batch", stdin=b"set  x\n"), C("batch", stdin=b"set\n"),
                        C("batch", stdin=b"set ok 1\ndel a b\n"), C("batch", stdin=b"del\n"), C("batch", stdin=b"del \n"),
                        C("batch", stdin=b" set a 1\n"), C("batch", stdin=b"SET a 1\n"), C("batch", stdin=b"set a 1\r\nset b 2\r\n"),
                        C("get", "a"), C("get", "b"), C("batch", stdin=b"set k " + b"v" * (MAXV + 1) + b"\n"), C("batch", stdin=b"set k " + b"v" * MAXV + b"\n"),
                        C("batch", stdin=b"set " + b"k" * 256 + b" v\n"), C("batch", stdin=b"set " + b"k" * 255 + b" v\ndel " + b"k" * 255 + b"\n"),
                        C("list"), C("stats"), C("verify"), C("compact"), C("list"), C("stats")]))
    S.append(("batch-first", [C("batch", stdin=b"del nothing\n"), C("stats"), C("list"), C("batch", stdin=b"set a 1\nset a 2\ndel a\nset a 3\n"), C("get", "a"), C("stats")]))
    S.append(("batch-bad-first-file", [C("batch", stdin=b"set a 1\nnope\n"), C("stats"), C("list")]))
    S.append(("missing-file", [C("stats"), C("list"), C("get", "k"), C("del", "k"), C("verify"), C("stats"), C("batch", stdin=b""), C("list", "a"),
                               C("set", "k", "v"), C("stats")]))
    S.append(("empty-file", [MUT("empty", put(b"")), C("stats"), C("get", "k"), C("list"), C("verify"), C("del", "k"), C("stats"), C("set", "a", "1"), C("verify"), C("stats")]))
    for nm, junk in [("magic-prefix-2", b"KV"), ("magic-prefix-4", b"KVL1"), ("magic-prefix-1", b"K")]:
        S.append((nm, [MUT(nm, put(junk)), C("stats"), C("verify"), C("get", "k"), C("list"), C("set", "a", "1"), C("stats"), C("verify"), C("get", "a")]))
    for nm, junk in [("foreign-text", b"hello world, this is not a store"), ("foreign-ver", b"KVL2\n"), ("foreign-short", b"abc"), ("foreign-4", b"KVLx"),
                     ("foreign-magic-no-nl", b"KVL1x")]:
        S.append((nm, [MUT(nm, put(junk)), C("stats"), C("verify"), C("get", "k"), C("list"), C("set", "a", "1"), C("del", "a"), C("batch", stdin=b"set a 1\n"),
                       C("compact"), C("get", ""), C("set", "", "v")]))
    S.append(("magic-only", [MUT("magic", put(MAGIC)), C("stats"), C("verify"), C("list"), C("get", "a"), C("set", "a", "1"), C("stats")]))
    # recovery
    pre = [C("set", "a", "1"), C("set", "b", "22"), C("set", "c", "333"), C("batch", stdin=b"set d 4\nset e 5\ndel a\n"), C("set", "f", "6")]
    for nm, mut in [("trunc-1", trunc(1)), ("trunc-3", trunc(3)), ("trunc-8", trunc(8)), ("trunc-12", trunc(12)),
                    ("garbage", append(b"\x00\x01garbage")), ("zeros", append(b"\x00" * 40)), ("short-header", append(b"\x00\x00\x00")),
                    ("huge-len", append(u32(0xFFFFFFF0) + u32(0) + b"x")), ("flip-crc-last", flip(9)), ("flip-payload-last", flip(1)),
                    ("flip-batch", flip(60)), ("partial-magic-tail", append(b"KVL1\n"))]:
        S.append(("recover-" + nm, pre + [C("stats"), C("verify"), C("list"), C("get", "f"), C("get", "e"), MUT(nm, mut), C("stats"), C("verify"), C("list"),
                                          C("get", "a"), C("get", "b"), C("get", "f"), C("get", "e"), C("del", "zz"), C("stats"), C("set", "g", "7"), C("stats"),
                                          C("verify"), C("list"), C("get", "g")]))
    bad_payloads = {
        "unknown-op": b"X" + u32(1) + b"k",
        "zero-len": b"",
        "set-leftover": enc_set(b"zz", b"v") + b"extra",
        "del-leftover": enc_del(b"zz") + b"!",
        "set-klen-overrun": b"S" + u32(99) + b"kk",
        "set-no-vlen": b"S" + u32(2) + b"kk",
        "set-vlen-overrun": b"S" + u32(2) + b"kk" + u32(9) + b"v",
        "batch-count-high": b"B" + u32(3) + enc_set(b"x", b"1") + enc_set(b"y", b"2"),
        "batch-count-low": b"B" + u32(1) + enc_set(b"x", b"1") + enc_set(b"y", b"2"),
        "batch-short": b"B" + b"\x00",
        "batch-bad-sub": b"B" + u32(1) + b"Q" + u32(0),
    }
    for nm, payload in bad_payloads.items():
        # a bad record with a valid CRC, then a perfectly good record that must be ignored with it
        def mut(s, payload=payload):
            return s + u32(len(payload)) + u32(zlib.crc32(payload) & 0xFFFFFFFF) + payload + rec(enc_set(b"after", b"ignored"))
        S.append(("badpayload-" + nm, pre + [MUT(nm, mut), C("stats"), C("verify"), C("get", "after"), C("list"), C("set", "z", "1"), C("stats"), C("list"), C("verify")]))
    good_empty_batch = b"B" + u32(0)
    S.append(("empty-batch-record", pre + [MUT("eb", lambda s: s + rec(good_empty_batch)), C("stats"), C("verify"), C("set", "z", "1"), C("stats")]))
    S.append(("corrupt-middle", pre + [MUT("mid", flip(60)), C("stats"), C("list"), C("verify"), C("compact"), C("stats"), C("list"), C("verify")]))
    S.append(("garbage-then-del", pre + [MUT("g", append(b"\xde\xad\xbe\xef\x00")), C("del", "b"), C("stats"), C("verify"), C("list")]))
    S.append(("garbage-then-batch", pre + [MUT("g", append(b"\xde\xad\xbe\xef\x00")), C("batch", stdin=b"set q 1\n"), C("stats"), C("verify"), C("list")]))
    # compaction
    S.append(("compact-basic", pre + [C("set", "a", "again"), C("del", "c"), C("compact"), C("stats"), C("list"), C("get", "a"), C("verify"),
                                      C("compact"), C("stats"), C("set", "n", "1"), C("stats")]))
    S.append(("compact-torn", pre + [MUT("g", append(b"junk")), C("compact"), C("stats"), C("verify"), C("list")]))
    S.append(("compact-missing", [C("compact"), C("stats"), C("verify"), C("set", "a", "1"), C("compact"), C("stats")]))
    S.append(("compact-empty-store", [C("set", "a", "1"), C("del", "a"), C("compact"), C("stats"), C("list"), C("verify")]))
    S.append(("compact-empty-file", [MUT("e", put(b"")), C("compact"), C("stats")]))
    S.append(("compact-partial-magic", [MUT("e", put(b"KV")), C("compact"), C("stats")]))
    S.append(("compact-notkv", [MUT("e", put(b"not a store at all")), C("compact"), C("stats")]))
    S.append(("compact-binary", [C("set", "z", "-", stdin=bytes(range(256))), C("set", "a", "-", stdin=b""), C("set", "m", "x"), C("compact"), C("get", "z"), C("list"), C("stats")]))
    S.append(("stale-tmp", [TMP(b"half-written compaction garbage"), C("stats"), C("list"), C("get", "k"), C("set", "a", "1"), C("get", "a"), C("del", "a"),
                            C("batch", stdin=b"set b 2\n"), C("verify"), C("list"), C("compact"), C("stats"), C("list")]))
    S.append(("stale-tmp-compact-first", [TMP(b"x" * 5000), C("compact"), C("stats"), C("set", "a", "1"), TMP(b"y"), C("compact"), C("get", "a")]))
    S.append(("sorted-bytewise", [C("set", k, "v") for k in ["b", "B", "a", "ab", "a ", "é", "~", "!", "A", "aa", "a\t"]] + [C("list"), C("list", "a"), C("compact"), C("list"), C("stats")]))
    # random sequences, with occasional damage
    for seed in range(8):
        rng = random.Random(1000 + seed)
        keys = [b"k%d" % i for i in range(6)] + [b"k", b"kk", b"", b"x y"]
        steps = []
        for _ in range(45):
            r = rng.random()
            k = rng.choice(keys)
            kk = k.decode()
            if r < 0.28:
                steps.append(C("set", kk, "v%d" % rng.randint(0, 99)))
            elif r < 0.38:
                steps.append(C("get", kk))
            elif r < 0.5:
                steps.append(C("del", kk))
            elif r < 0.58:
                steps.append(C("list", rng.choice(["", "k", "k1", "x"])))
            elif r < 0.72:
                lines = []
                for _ in range(rng.randint(0, 4)):
                    kind = rng.random()
                    if kind < 0.6:
                        lines.append(b"set k%d v%d" % (rng.randint(0, 5), rng.randint(0, 9)))
                    elif kind < 0.9:
                        lines.append(b"del k%d" % rng.randint(0, 5))
                    else:
                        lines.append(rng.choice([b"oops", b"set", b"del a b", b""]))
                steps.append(C("batch", stdin=b"\n".join(lines) + (b"\n" if lines and rng.random() < 0.7 else b"")))
            elif r < 0.8:
                steps.append(C("stats"))
            elif r < 0.84:
                steps.append(C("compact"))
            elif r < 0.88:
                steps.append(C("verify"))
            elif r < 0.94:
                steps.append(MUT("junk", lambda s, n=rng.randint(1, 20): (s or MAGIC) + bytes(range(n))))
            else:
                steps.append(MUT("cut", lambda s, n=rng.randint(1, 6): s[:max(0, len(s) - n)] if s else s))
        S.append(("random-%d" % seed, steps))
    # one fully literal check of the byte format
    return S


def literal_checks(kv):
    d = tempfile.mkdtemp(prefix="kv-lit-")
    try:
        db = os.path.join(d, "db")

        def go(*a, stdin=b""):
            return subprocess.run([kv, db] + list(a), input=stdin, cwd=d, capture_output=True, timeout=30)
        go("set", "ab", "xyz")
        want = (b"KVL1\n" + b"\x00\x00\x00\x0e" + struct.pack(">I", zlib.crc32(b"S\x00\x00\x00\x02ab\x00\x00\x00\x03xyz") & 0xFFFFFFFF)
                + b"S\x00\x00\x00\x02ab\x00\x00\x00\x03xyz")
        got = open(db, "rb").read()
        if got != want:
            return "literal byte layout of a set record is wrong: got %r, want %r" % (got, want)
        go("del", "ab")
        want += b"\x00\x00\x00\x07" + struct.pack(">I", zlib.crc32(b"D\x00\x00\x00\x02ab") & 0xFFFFFFFF) + b"D\x00\x00\x00\x02ab"
        if open(db, "rb").read() != want:
            return "literal byte layout of a delete record is wrong"
        os.remove(db)
        go("batch", stdin=b"set a 1\ndel a\n")
        p = b"B\x00\x00\x00\x02" + b"S\x00\x00\x00\x01a\x00\x00\x00\x011" + b"D\x00\x00\x00\x01a"
        want = b"KVL1\n" + u32(len(p)) + u32(zlib.crc32(p) & 0xFFFFFFFF) + p
        if open(db, "rb").read() != want:
            return "literal byte layout of a batch record is wrong: got %r" % open(db, "rb").read()
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    tmp = tempfile.mkdtemp(prefix="grade-")
    try:
        work = os.path.join(tmp, "ws")
        shutil.copytree(ws, work, ignore=shutil.ignore_patterns("kv"))
        if not os.path.exists(os.path.join(work, "go.mod")):
            print("FAIL: go.mod is missing")
            return 1
        kv = os.path.join(tmp, "kv")
        env = dict(os.environ, GOFLAGS="-buildvcs=false", GOTOOLCHAIN="local", GOPROXY="off", GO111MODULE="on", CGO_ENABLED="0")
        try:
            b = subprocess.run(["go", "build", "-o", kv, "."], cwd=work, capture_output=True, text=True, env=env, timeout=240)
        except subprocess.TimeoutExpired:
            print("FAIL: go build timed out")
            return 1
        if b.returncode != 0:
            print("FAIL: go build failed: " + b.stderr[-500:])
            return 1
        msg = literal_checks(kv)
        if msg:
            print("FAIL: " + msg)
            return 1
        scs = scenarios()
        with ThreadPoolExecutor(8) as ex:
            results = list(ex.map(lambda s: run_scenario(s[0], kv, s[1]), scs))
        bad = [r for r in results if r]
        if bad:
            print("FAIL: %d of %d scenarios failed; first: %s" % (len(bad), len(results), bad[0]))
            for x in bad[1:4]:
                print("  also: " + x)
            return 1
        print("%d scenarios, %d steps" % (len(scs), sum(len(s[1]) for s in scs)))
        print("PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


sys.exit(main())
