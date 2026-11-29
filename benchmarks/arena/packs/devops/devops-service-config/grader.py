import copy
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
from oracle import Err, build  # noqa: E402

tmp = tempfile.mkdtemp(prefix="svcgrade-")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "gen.py")):
    fail("gen.py is missing")
SCRIPT = os.path.join(tmp, "gen_under_test.py")
shutil.copy(os.path.join(ws, "gen.py"), SCRIPT)

TOKEN = re.compile(r'\s+|#[^\n]*|"([^"]*)"|([{};])|([^\s{};"#]+)')


def parse(text):
    toks = []
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise ValueError("cannot tokenize at %r" % text[pos:pos + 20])
        pos = m.end()
        if m.group(1) is not None:
            toks.append(("s", m.group(1)))
        elif m.group(2):
            toks.append(("p", m.group(2)))
        elif m.group(3):
            toks.append(("s", m.group(3)))

    def block(i, top):
        nodes = []
        while i < len(toks):
            if toks[i] == ("p", "}"):
                if top:
                    raise ValueError("unbalanced }")
                return nodes, i + 1
            words = []
            while i < len(toks) and toks[i][0] == "s":
                words.append(toks[i][1])
                i += 1
            if i >= len(toks):
                raise ValueError("missing ; or }")
            if toks[i] == ("p", ";"):
                if not words:
                    raise ValueError("empty directive")
                nodes.append((words[0], words[1:], None))
                i += 1
            elif toks[i] == ("p", "{"):
                kids, i = block(i + 1, False)
                nodes.append((words[0], words[1:], kids))
            else:
                raise ValueError("unexpected }")
        if not top:
            raise ValueError("missing }")
        return nodes, i

    return block(0, True)[0]


def first_diff(a, b, path=""):
    if len(a) != len(b):
        return "%s: %d items, expected %d (got %r ... expected %r)" % (path or "file", len(a), len(b), [x[0] for x in a][:12], [x[0] for x in b][:12])
    for i, (x, y) in enumerate(zip(a, b)):
        if x[0] != y[0] or x[1] != y[1]:
            return "%s[%d]: got `%s %s`, expected `%s %s`" % (path or "file", i, x[0], " ".join(x[1]), y[0], " ".join(y[1]))
        if (x[2] is None) != (y[2] is None):
            return "%s[%d] %s: block/directive mismatch" % (path or "file", i, x[0])
        if x[2] is not None:
            d = first_diff(x[2], y[2], "%s/%s" % (path, x[0]))
            if d:
                return d
    return None


def run(inv_path, outdir, env):
    try:
        return subprocess.run(["python3", "-I", SCRIPT, inv_path, outdir, "--env", env], capture_output=True, text=True, timeout=30, cwd=tmp)
    except subprocess.TimeoutExpired:
        fail("gen.py timed out")


def listing(d):
    return {f: open(os.path.join(d, f), "rb").read() for f in os.listdir(d)} if os.path.isdir(d) else None


counter = [0]


def check(label, inv, env):
    counter[0] += 1
    inv_path = os.path.join(tmp, "inv%d.json" % counter[0])
    with open(inv_path, "w") as f:
        json.dump(inv, f)
    out = os.path.join(tmp, "out %d" % counter[0])
    os.makedirs(out)
    with open(os.path.join(out, "stale.conf"), "w") as f:
        f.write("stale\n")
    with open(os.path.join(out, "notes.txt"), "w") as f:
        f.write("keep\n")
    before = listing(out)
    try:
        want = build(copy.deepcopy(inv), env)
        err = None
    except Err as e:
        want, err = None, str(e)
    r = run(inv_path, out, env)
    if err is not None:
        if r.returncode != 2:
            fail("%s (env %s): expected exit 2 (%s), got %d" % (label, env, err, r.returncode))
        if not r.stderr.strip():
            fail("%s: no message on stderr for an error" % label)
        if listing(out) != before:
            fail("%s: OUTDIR was changed although the run failed" % label)
        return False
    if r.returncode != 0:
        fail("%s (env %s): gen.py exited %d: %s" % (label, env, r.returncode, r.stderr.strip()[-300:]))
    got = listing(out)
    if got.pop("notes.txt", None) != b"keep\n":
        fail("%s: a non-.conf file in OUTDIR was removed or changed" % label)
    if set(got) != set(want):
        fail("%s (env %s): files written %r, expected %r" % (label, env, sorted(got), sorted(want)))
    for name, nodes in want.items():
        try:
            tree = parse(got[name].decode())
        except ValueError as e:
            fail("%s: %s is not parseable: %s" % (label, name, e))
        d = first_diff(tree, nodes)
        if d:
            fail("%s (env %s), %s: %s" % (label, env, name, d))
    return True


EXAMPLE = json.load(open(os.path.join(here, "hidden", "example.json")))
for env in ("dev", "staging", "prod"):
    check("example", EXAMPLE, env)


def mut(fn):
    inv = copy.deepcopy(EXAMPLE)
    fn(inv)
    return inv


errors = {
    "duplicate name": lambda i: i["services"].append(copy.deepcopy(i["services"][0])),
    "missing name": lambda i: i["services"][0].pop("name"),
    "unknown group": lambda i: i["services"][1].update(group="nope"),
    "unknown extends": lambda i: i["groups"]["internal"].update(extends="nope"),
    "no port": lambda i: i["defaults"].pop("port"),
    "tls without domains": lambda i: i["groups"]["web"].update(domains=[]),
    "static without root": lambda i: i["services"][0]["locations"].append({"path": "/x/", "proxy": False}),
}
for label, fn in errors.items():
    inv = mut(fn)
    if label == "no port":
        # only services that produce a file need a port: make the second service disabled-by-hosts first
        pass
    if check("error: " + label, inv, "prod") is not False:
        fail("error case %r unexpectedly succeeded in the model" % label)
# A disabled service with a missing port is not an error; neither is one without hosts.
inv = mut(lambda i: (i["defaults"].pop("port"), i["services"][0].update(port=9000), i["services"][1].update(envs=["dev"])))
if check("disabled service without port", inv, "prod") is not True:
    fail("model: expected success")
check("unknown environment", EXAMPLE, "qa")

# Randomized inventories.
rng = random.Random(77)
ENVS = ["dev", "staging", "prod"]
WORDS = ["alpha", "beta", "gamma", "delta", "omega", "sigma", "kappa", "zeta", "eta", "theta", "iota", "lambda"]


def rand_config(rng, full):
    c = {}

    def maybe(p):
        return rng.random() < p

    if maybe(0.5 if not full else 0.9):
        c["domains"] = rng.sample(["${name}.corp.test", "www.${name}.test", "*.wild.test", "api-${env}.test", "plain.test"], rng.randint(1, 3))
    if maybe(0.4):
        c["tls"] = rng.choice([True, False, None, {}, {"hsts": True}, {"min_version": "1.3"}, {"cert": "/c/${env}/${name}.crt", "key": "/c/k.key", "hsts": True, "min_version": "1.2"}, {"hsts": None}])
    if maybe(0.5):
        hosts = []
        for _ in range(rng.randint(1, 3)):
            kind = rng.random()
            if kind < 0.3:
                hosts.append("%s-{%s..%s}.int" % (rng.choice(WORDS), "0" + str(rng.randint(1, 3)), "0" + str(rng.randint(4, 6))))
            elif kind < 0.5:
                hosts.append("%s-{%d..%d}.int" % (rng.choice(WORDS), rng.randint(8, 9), rng.randint(10, 12)))
            elif kind < 0.7:
                hosts.append({"host": rng.choice(WORDS) + ".int", "weight": rng.randint(1, 5), "backup": maybe(0.5)})
            elif kind < 0.85:
                hosts.append({"host": "${name}-" + rng.choice(["a", "b"]) + ".${env}.int", "envs": rng.sample(ENVS, rng.randint(1, 2))})
            else:
                hosts.append(rng.choice(WORDS) + ".int")
        c["hosts"] = hosts
    if maybe(0.3):
        c["port"] = rng.choice([80, 8080, 9000, 3000])
    if maybe(0.3):
        c["balance"] = rng.choice(["least_conn", "ip_hash", "round_robin", None])
    if maybe(0.3):
        c["keepalive"] = rng.choice([0, 16, 32, None])
    if maybe(0.3):
        c["rate_limit"] = rng.choice([5, 10, 50, None])
    if maybe(0.3):
        c["timeout"] = rng.choice([30, 60, None])
    if maybe(0.3):
        c["max_body"] = rng.choice(["1m", "50m", None])
    if maybe(0.2):
        c["log"] = rng.choice(["off", None])
    if maybe(0.2):
        c["log_format"] = rng.choice(["main", "json", None])
    if maybe(0.5):
        hdr = {}
        for h in rng.sample(["X-Frame-Options", "X-Env", "Cache-Control", "X-a", "Referrer-Policy", "x-lower"], rng.randint(1, 3)):
            hdr[h] = rng.choice(["DENY", "${env}", "no store", "1", None])
        c["headers"] = hdr
    if maybe(0.3):
        c["health"] = rng.choice(["/healthz", "/up", "/status/health"])
    if maybe(0.35):
        locs = []
        for p in rng.sample(["/", "/api/", "/static/", "/a", "/long/path/here/", "/img/"], rng.randint(1, 3)):
            loc = {"path": p}
            if p in ("/static/", "/img/"):
                loc.update(proxy=False, root="/srv/${name}" + p)
            if maybe(0.4):
                loc["cache_seconds"] = rng.choice([60, 3600, 0])
            locs.append(loc)
        if maybe(0.3):
            locs.append({"path": "= /exact"})
        c["locations"] = locs
    if maybe(0.12):
        c["maintenance"] = rng.choice([True, False, None])
    if maybe(0.15):
        c["envs"] = rng.sample(ENVS, rng.randint(1, 3))
    return c


ok_count = 0
for n in range(36):
    inv = {"envs": ENVS, "defaults": {"port": 8080, "domains": ["${name}.corp.test"], "hosts": ["base-{1..2}.int"], **{k: v for k, v in rand_config(rng, False).items() if k not in ("domains", "port", "hosts")}}, "groups": {}, "services": []}
    gnames = rng.sample(["web", "api", "batch", "edge"], rng.randint(0, 3))
    for i, g in enumerate(gnames):
        cfg = rand_config(rng, False)
        if i > 0 and rng.random() < 0.7:
            cfg["extends"] = gnames[i - 1]
        inv["groups"][g] = cfg
    for i in range(rng.randint(3, 7)):
        s = rand_config(rng, False)
        s["name"] = "svc%d-%s" % (i, rng.choice(WORDS))
        if gnames and rng.random() < 0.8:
            s["group"] = rng.choice(gnames)
        if rng.random() < 0.5:
            s["overrides"] = {e: rand_config(rng, False) for e in rng.sample(ENVS, rng.randint(1, 2))}
        inv["services"].append(s)
    for env in ENVS:
        if check("random %d" % n, inv, env):
            ok_count += 1
if ok_count < 60:
    fail("grader self-check: only %d random cases were valid" % ok_count)

shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
