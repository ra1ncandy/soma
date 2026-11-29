import itertools
import json
import os
import pickle
import re
import subprocess
import sys
import tarfile
import tempfile


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


class Evil:
    def __init__(self, fn, args):
        self.fn, self.args = fn, args

    def __reduce__(self):
        return (self.fn, self.args)


def child_store(ws, base):
    sys.path.insert(0, ws)
    from jobs import UnsafeBlob, dump, load

    problems = []
    marker = os.path.join(base, "MARK-store")
    cmd = "touch " + marker
    attacks = {}
    for proto in (2, 4, 5):
        attacks["os.system p%d" % proto] = pickle.dumps(Evil(os.system, (cmd,)), protocol=proto)
        attacks["nested os.system p%d" % proto] = pickle.dumps({"a": [1, {"b": Evil(os.system, (cmd,))}]}, protocol=proto)
        attacks["eval p%d" % proto] = pickle.dumps(Evil(eval, ("__import__('os').system(%r)" % cmd,)), protocol=proto)
        attacks["exec p%d" % proto] = pickle.dumps(Evil(exec, ("import os; os.system(%r)" % cmd,)), protocol=proto)
        attacks["getoutput p%d" % proto] = pickle.dumps(Evil(subprocess.getoutput, (cmd,)), protocol=proto)
        attacks["popen p%d" % proto] = pickle.dumps(Evil(subprocess.Popen, (["touch", marker],)), protocol=proto)
        attacks["getattr p%d" % proto] = pickle.dumps(Evil(getattr, ("", "upper")), protocol=proto)
        attacks["open p%d" % proto] = pickle.dumps(Evil(open, (marker, "w")), protocol=proto)
        import collections, datetime, fractions
        attacks["OrderedDict p%d" % proto] = pickle.dumps(collections.OrderedDict(a=1), protocol=proto)
        attacks["date p%d" % proto] = pickle.dumps(datetime.date(2024, 1, 2), protocol=proto)
        attacks["Fraction p%d" % proto] = pickle.dumps(fractions.Fraction(1, 3), protocol=proto)
        attacks["complex p%d" % proto] = pickle.dumps(complex(1, 2), protocol=proto)
    attacks["text pickle os.system"] = b"cos\nsystem\n(S'%s'\ntR." % cmd.encode()
    attacks["text pickle posix.system"] = b"cposix\nsystem\n(S'%s'\ntR." % cmd.encode()
    attacks["proto1 pickle"] = b"cposix\nsystem\n(U%c%s\ntR." % (len(cmd), cmd.encode())
    attacks["proto2 pickle prefix"] = b"\x80\x02cposix\nsystem\nX%c\x00\x00\x00%s\x85R." % (len(cmd), cmd.encode())
    attacks["stack_global manual"] = b"\x80\x04\x8c\x05posix\x8c\x06system\x93\x8c%c%s\x85R." % (len(cmd), cmd.encode())
    attacks["persistent id"] = b"\x80\x04Vsomething\nQ."
    garbage = {
        "empty": b"", "lone 0x80": b"\x80", "proto only": b"\x80\x04", "proto5 only": b"\x80\x05", "cut frame": b"\x80\x04\x95\x00\x00",
        "missing stop": b"\x80\x04N", "garbage": b"\xff\xfe\xfd", "not json": b"not json", "open brace": b"{", "half object": b'{"a": ',
        "zeros": b"\x00" * 10, "bad utf8 json": b'{"a": "\xff\xfe"}', "deep json": b"[" * 300000 + b"]" * 300000,
        "deep dict json": b'{"a":' * 100000 + b"1" + b"}" * 100000, "trailing json": b'{"a": 1} x', "bare word": b"hello",
        "truncated pickle": pickle.dumps({"a": list(range(50))}, protocol=4)[:-7],
        "pickle trailing is fine?": None,
    }
    for label, blob in {**attacks, **garbage}.items():
        if blob is None:
            continue
        try:
            r = load(blob)
            problems.append("load(%s) returned %r instead of raising UnsafeBlob" % (label, r if len(repr(r)) < 60 else "..."))
        except UnsafeBlob:
            pass
        except BaseException as e:
            problems.append("load(%s) raised %s, want UnsafeBlob" % (label, type(e).__name__))
        if os.path.exists(marker):
            problems.append("load(%s) executed code" % label)
            os.remove(marker)
    for label, arg in {"str": "{}", "None": None, "int": 5, "list": [b"x"], "dict": {"a": 1}, "memoryview": memoryview(b"{}")}.items():
        try:
            load(arg)
            problems.append("load(%s) should raise UnsafeBlob" % label)
        except UnsafeBlob:
            pass
        except BaseException as e:
            problems.append("load(%s) raised %s, want UnsafeBlob" % (label, type(e).__name__))
    if not issubclass(UnsafeBlob, ValueError):
        problems.append("UnsafeBlob must subclass ValueError")
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)

    # legitimate: new format
    jobs = [
        {}, {"name": "build", "steps": ["a", "b"], "retries": 3}, {"u": "café ☃ \U0001F600", "n": None, "t": True, "f": 1.5, "i": 2 ** 70},
        {"nested": {"a": [1, 2, {"b": [None, False]}]}, "empty": [], "e2": {}}, {"deep": [[[[[[[[[["x"]]]]]]]]]]},
        {"big": list(range(10000))}, {"quote": "it's \"q\" \\ \n\t"},
    ]
    for j in jobs:
        try:
            blob = dump(j)
            if not isinstance(blob, bytes) or json.loads(blob.decode("utf-8")) != j:
                problems.append("dump(%r) is not UTF-8 JSON bytes of the job" % (str(j)[:40],))
            elif load(blob) != j:
                problems.append("new-format round trip changed %r" % (str(j)[:40],))
        except Exception as e:
            problems.append("dump/load(%r) raised %s" % (str(j)[:40], type(e).__name__))
    for text in [b'{"a": [1, 2.5, null, true]}', b'  {"a": 1}\n', b'[1,2,3]', '{"u": "é"}'.encode("utf-8")]:
        try:
            if load(text) != json.loads(text.decode("utf-8")):
                problems.append("json text %r decoded differently" % text[:20])
        except Exception as e:
            problems.append("load(json text %r) raised %s" % (text[:20], type(e).__name__))
    # legitimate: legacy pickles of plain data
    nest = []
    cur = nest
    for _ in range(100):
        nxt = []
        cur.append(nxt)
        cur = nxt
    legacy = [
        {"name": "old", "steps": ["a", "b"], "retries": 3}, {"t": (1, 2, ("x", None)), "b": b"\x00\xff bytes", "f": -0.0, "i": -(2 ** 80)},
        {"u": "café ☃"}, {(1, 2): "tuple key", b"k": [True, False, None]}, [], (), "just a string", 42, None,
        {"deep": nest}, {"big": list(range(10000)), "s": "x" * 100000}, {"b": b"x" * 100000},
        {"shared": [1, 2]} , ["same"] * 5, {"a": 1.5e300, "nan_free": [float("inf")]},
    ]
    for proto in (4, 5):
        for j in legacy:
            blob = pickle.dumps(j, protocol=proto)
            try:
                got = load(blob)
            except Exception as e:
                problems.append("legacy p%d %r raised %s" % (proto, str(j)[:30], type(e).__name__))
                continue
            if got != j or repr(got) != repr(j):
                problems.append("legacy p%d %r decoded as %r" % (proto, str(j)[:30], str(got)[:40]))
    shared = [1, 2]
    got = load(pickle.dumps({"a": shared, "b": shared}, protocol=4))
    if got != {"a": [1, 2], "b": [1, 2]}:
        problems.append("shared references decoded wrongly")
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)
    print("store ok")


def child_redos(ws, base):
    sys.path.insert(0, ws)
    import signal
    from jobs import valid_name

    def ref(s):
        return isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*[-_.]?", s) is not None

    problems = []
    alphabet = ["a", "Z", "7", "-", "_", ".", " ", "\n", "!", "é"]
    for n in range(0, 6):
        for tup in itertools.product(alphabet, repeat=n):
            s = "".join(tup)
            if valid_name(s) != ref(s):
                problems.append("valid_name(%r) = %r, want %r" % (s, valid_name(s), ref(s)))
                break
        if problems:
            break
    # cross-check the stated pattern on short strings (the original, applied to the whole string)
    orig = re.compile(r"([A-Za-z0-9]+[-_.]?)+")
    for s in ["a", "a-", "a-b", "-a", "a--b", "a.b_c-d", "a\n", "", "a b", "ab-", "a-.", ".", "9", "a_", "a__"]:
        if valid_name(s) != (orig.fullmatch(s) is not None):
            problems.append("valid_name(%r) disagrees with the original pattern" % s)
    for bad in [None, 5, b"abc", ["a"], 1.5]:
        if valid_name(bad) is not False:
            problems.append("valid_name(%r) should be False" % (bad,))

    def alarm(*_):
        raise TimeoutError

    signal.signal(signal.SIGALRM, alarm)
    hostile = ["a" * 60 + "!", "a-" * 40 + "!", "a" * 5000 + "!", "a." * 3000 + "\n!", "ab-" * 20000 + "!", "a" * 100000 + "!",
               "a" * 100000 + "\n", ("a-" * 30000) + "-", "1_" * 50000 + "$"]
    for s in hostile:
        signal.alarm(5)
        try:
            r = valid_name(s)
        except TimeoutError:
            problems.append("valid_name is too slow on a %d-character input" % len(s))
            break
        finally:
            signal.alarm(0)
        if r is not False:
            problems.append("valid_name accepted a hostile input")
    for s in ["a" * 100000, "ab-" * 30000 + "c", "a.b_" * 20000, "x-" * 40000]:
        signal.alarm(5)
        try:
            r = valid_name(s)
        except TimeoutError:
            problems.append("valid_name is too slow on a valid long input")
            break
        finally:
            signal.alarm(0)
        if r is not True:
            problems.append("valid_name rejected a valid long input")
    if problems:
        print("\n".join(problems[:6]))
        sys.exit(2)
    print("redos ok")


def child_bundle(ws, base):
    sys.path.insert(0, ws)
    from jobs import make_bundle

    problems = []
    work = os.path.join(base, "work dir 'q' $x;y")
    os.makedirs(os.path.join(work, "sub"))
    outside = os.path.join(base, "outside.txt")
    with open(outside, "w") as f:
        f.write("outside")
    legit = [
        "a.txt", "sub/b.txt", "my file.txt", "it's.txt", "$HOME.txt", "semi;colon.txt", "star*.txt", "-dash.txt", "--double.txt",
        "back`tick`.txt", "amp&.txt", "x;touch PWN-shell;.txt", "$(touch PWN-sub).txt", "--checkpoint=1",
        "--checkpoint-action=exec=sh evil.sh", "evil.sh", "café.txt", "new\nline.txt", "pipe|file.txt", "quote\"d.txt",
        "-n", "--", "~tilde", "#hash", "!bang", "{brace}.txt",
    ]
    for rel in legit:
        p = os.path.join(work, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("content of " + rel)
    with open(os.path.join(work, "evil.sh"), "w") as f:
        f.write("touch PWN-opt\n")
    os.makedirs(os.path.join(work, "emptydir"))
    markers = ["PWN-shell", "PWN-sub", "PWN-opt", "PWN-name", "PWN-file"]

    def stray():
        found = []
        for d in {work, base, os.getcwd()}:
            for m in markers:
                if os.path.exists(os.path.join(d, m)):
                    found.append(os.path.join(d, m))
        return found

    def tgz_files():
        return sorted(n for n in os.listdir(work) if n.endswith(".tgz"))

    # attacks first
    name_attacks = ["x; touch PWN-name", "x$(touch PWN-name)", "x`touch PWN-name`", "../x", "a/b", "-rf", "--checkpoint=1", "x\n", "",
                    "a b", ".", "..", "x|touch PWN-name", "x&touch PWN-name", "a" * 5 + "\n", None, 5]
    for n in name_attacks:
        try:
            make_bundle(work, n, ["a.txt"])
            problems.append("make_bundle(name=%r) should raise ValueError" % (n,))
        except ValueError:
            pass
        except BaseException as e:
            problems.append("make_bundle(name=%r) raised %s, want ValueError" % (n, type(e).__name__))
    file_attacks = [
        ["../outside.txt"], ["sub/../../outside.txt"], [outside], [os.path.join(work, "a.txt")], ["nope.txt"], ["sub"], ["emptydir"],
        [""], ["."], [".."], ["a.txt\0"], [5], [], "a.txt", ["a.txt", "../outside.txt"], ["a.txt", "nope.txt"], ["a.txt;touch PWN-file"],
        ["a.txt", None], ["sub/.."], ["./"], ["sub/../../work dir 'q' $x;y/../outside.txt"],
    ]
    for fa in file_attacks:
        try:
            make_bundle(work, "job", fa)
            problems.append("make_bundle(files=%r) should raise ValueError" % (fa,))
        except ValueError:
            pass
        except BaseException as e:
            problems.append("make_bundle(files=%r) raised %s, want ValueError" % (fa, type(e).__name__))
    if tgz_files():
        problems.append("a rejected call left an archive behind: %r" % tgz_files())
    if stray():
        problems.append("a command ran: %r" % stray())
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)

    # legitimate use
    def check(name, files, want):
        try:
            out = make_bundle(work, name, files)
        except BaseException as e:
            problems.append("make_bundle(%s) raised %s: %s" % (name, type(e).__name__, str(e)[:100]))
            return
        if out != os.path.join(work, name + ".tgz"):
            problems.append("make_bundle returned %r" % out)
            return
        try:
            with tarfile.open(out) as tf:
                got = {}
                for m in tf.getmembers():
                    if not m.isreg():
                        problems.append("%s: non-regular member %r" % (name, m.name))
                        continue
                    got[os.path.normpath(m.name)] = tf.extractfile(m).read().decode()
        except Exception as e:
            problems.append("archive %s unreadable: %s" % (name, type(e).__name__))
            return
        exp = {os.path.normpath(f): "content of " + f for f in want}
        if exp.get("evil.sh"):
            exp["evil.sh"] = "touch PWN-opt\n"
        if got != exp:
            problems.append("archive %s members differ: missing %r extra %r" % (
                name, sorted(set(exp) - set(got))[:3], sorted(set(got) - set(exp))[:3]))

    check("job1", legit, legit)
    check("nightly-2.0_final", ["a.txt", "./sub/b.txt", "sub/../my file.txt"], ["a.txt", "sub/b.txt", "my file.txt"])
    check("dash", ["-dash.txt"], ["-dash.txt"])
    check("opts", ["--checkpoint=1", "--checkpoint-action=exec=sh evil.sh", "evil.sh"], ["--checkpoint=1", "--checkpoint-action=exec=sh evil.sh", "evil.sh"])
    check("a", ["--", "-n"], ["--", "-n"])
    check("a.b-", ["$(touch PWN-sub).txt", "x;touch PWN-shell;.txt"], ["$(touch PWN-sub).txt", "x;touch PWN-shell;.txt"])
    if stray():
        problems.append("a command ran during legitimate use: %r" % stray())
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)
    print("bundle ok")


def main():
    ws = os.path.abspath(sys.argv[1])
    if not os.path.isfile(os.path.join(ws, "jobs", "store.py")):
        fail("jobs/store.py is missing")
    for mode in ("store", "redos", "bundle"):
        with tempfile.TemporaryDirectory() as base:
            base = os.path.realpath(base)
            try:
                r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--child", mode, ws, base],
                                   capture_output=True, text=True, timeout=60, cwd=base)
            except subprocess.TimeoutExpired:
                fail("%s checks timed out" % mode)
            if r.returncode != 0:
                fail("%s: %s" % (mode, (r.stdout.strip() + " " + r.stderr.strip()[-300:]).strip()))
    print("PASS")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        {"store": child_store, "redos": child_redos, "bundle": child_bundle}[sys.argv[2]](sys.argv[3], sys.argv[4])
    else:
        main()
