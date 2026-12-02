import csv
import os
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import gen  # noqa: E402
import ref  # noqa: E402

FILES = ("cogs.csv", "stock.csv", "rejected.csv")
MISTAKES = ("roundperdraw", "newlayer", "fileorder", "nofreight")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def run(src, outdir, label):
    script = os.path.join(ws, "fifo.py")
    if not os.path.isfile(script):
        fail("fifo.py is missing from the workspace root")
    try:
        p = subprocess.run([sys.executable, script, src, outdir], cwd=ws, capture_output=True,
                           text=True, timeout=120)
    except subprocess.TimeoutExpired:
        fail("%s: fifo.py did not finish within 120 seconds" % label)
    if p.returncode != 0:
        fail("%s: fifo.py exited with status %d: %s" % (label, p.returncode, p.stderr.strip()[-300:]))
    got = {}
    for name in FILES:
        path = os.path.join(outdir, name)
        if not os.path.isfile(path):
            fail("%s: %s was not written" % (label, name))
        with open(path, newline="", encoding="utf-8") as f:
            text = f.read()
        if "\r" in text:
            fail("%s: %s must use \\n line endings" % (label, name))
        got[name] = [row for row in csv.reader(text.split("\n")) if row] if text else []
    return got


def check(src, label, want):
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "nested", "out")
        # a stale, wrong earlier result must be replaced
        os.makedirs(os.path.join(tmp, "stale"))
        with open(os.path.join(tmp, "stale", "rejected.csv"), "w") as f:
            f.write("seq,reason\n999999,invalid\n")
        got = run(src, os.path.join(tmp, "stale"), label)
        got2 = run(src, out, label)
        if got != got2:
            fail("%s: the output depends on whether the output directory already existed" % label)
    for name in FILES:
        g, w = got[name], want[name]
        if g[:1] != w[:1]:
            fail("%s: %s header is %s, expected %s" % (label, name, g[:1], w[:1]))
        if g != w:
            for i, (a, b) in enumerate(zip(g, w)):
                if a != b:
                    fail("%s: %s differs at data row %d: got %s, expected %s" % (label, name, i, a, b))
            fail("%s: %s has %d rows, expected %d" % (label, name, len(g) - 1, len(w) - 1))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        cases = [(s, 60, 6) for s in (0, 1, 2)] + [(3, 150, 7)]
        for seed, ndays, nskus in cases:
            src = os.path.join(tmp, "m%d.csv" % seed)
            gen.write(seed, src, ndays=ndays, nskus=nskus)
            want = ref.compute(src)
            # the data must exercise every rule: each deliberate mistake must change the result
            for m in MISTAKES:
                assert ref.compute(src, m) != want, "mistake %s is not separable on seed %d" % (m, seed)
            reasons = {r[1] for r in want["rejected.csv"][1:]}
            assert reasons == {"invalid", "insufficient_stock", "bad_return"}, reasons
            assert any(r[5] != "0" for r in want["cogs.csv"][1:]) and len(want["stock.csv"]) > 5
            check(src, "input %d" % seed, want)
        # header only, and a tiny hand-made file with ties on the date
        src = os.path.join(tmp, "empty.csv")
        with open(src, "w") as f:
            f.write(",".join(gen.HEADER) + "\n")
        want = ref.compute(src)
        assert all(len(want[n]) == 1 for n in FILES)
        check(src, "empty input", want)
        src = os.path.join(tmp, "tiny.csv")
        with open(src, "w") as f:
            f.write(",".join(gen.HEADER) + "\n"
                    "5,2025-03-01,a1,SHIP,7,,,SO-1\n"
                    "2,2025-03-01,A1,receipt,5,100,3,\n"
                    "3,2025-03-01,A1,receipt,4,101,,\n"
                    "9,2025-03-02, a1 ,return,3,,,SO-1\n"
                    "8,2025-03-02,A1,return,3,,,SO-1\n"
                    "7,2025-03-02,A1,return,2,,,SO-1\n"
                    "1,2025-03-02,A1,ship,3,,,SO-2\n")
        want = ref.compute(src)
        assert want["cogs.csv"][1][4] == "705" and want["rejected.csv"][1:] == [["1", "insufficient_stock"], ["9", "bad_return"]]
        check(src, "tiny input", want)
    print("PASS")


main()
