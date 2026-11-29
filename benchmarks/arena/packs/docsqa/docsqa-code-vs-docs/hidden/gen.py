"""Corpus generator for docsqa-code-vs-docs (fictional project: Brindle, a job queue service).

build() -> (files, answers, traps, info). CLI: gen.py write DIR | answers | info
"""
import json
import os
import random
import sys

WORDS = ["alpha", "bravo", "cedar", "delta", "ember", "fjord", "gamma", "harbor", "ivory", "jolt", "kite", "lumen", "mosaic", "nova", "onyx", "prism"]
ENV_POOL = ["WORKERS", "LOG_LEVEL", "DATA_DIR", "REGION", "TLS_CERT", "STATS_PORT", "SPOOL_MB", "NODE_ID", "PEERS", "SHUTDOWN_GRACE", "AUDIT_PATH"]


def build():
    rng = random.Random(2718)
    bt = rng.choice([10, 15, 20, 25])
    k = rng.choice([2, 3, 4])
    add = rng.choice([5, 10, 15])
    dr = rng.choice([3, 4, 5])
    ov = rng.choice([1, 2, 7])
    base = rng.choice([4000, 5000, 7000])
    qfull = rng.randint(11, 29)
    pmaj, pmin = rng.randint(1, 3), rng.randint(2, 9)
    payload_truth_mod = rng.choice(["brindle/http/limits.py", "brindle/config/defaults.py"])
    payload_other_mod = "brindle/config/defaults.py" if payload_truth_mod == "brindle/http/limits.py" else "brindle/http/limits.py"
    env_names = rng.sample(ENV_POOL, 8)
    via_helper = env_names[:4]
    direct = env_names[4:]
    env_all = sorted("BRINDLE_" + n for n in env_names)
    routes = [("GET", "/health"), ("GET", "/metrics"), ("GET", "/metrics/raw"), ("POST", "/jobs"), ("GET", "/jobs/{id}"), ("DELETE", "/jobs/{id}"),
              ("POST", "/jobs/{id}/retry"), ("GET", "/queues"), ("POST", "/queues"), ("GET", "/queues/{name}/stats"), ("POST", "/debug/dump"),
              ("GET", "/debug/threads"), ("PUT", "/queues/{name}"), ("POST", "/admin/drain"), ("GET", "/version")]
    disabled_flag = {routes[10], routes[13]}      # enabled=False in the route table
    disabled_path = {"/metrics/raw", "/debug/threads"}   # DISABLED_ROUTES in flags.py
    active = [r for r in routes if r not in disabled_flag and r[1] not in disabled_path]
    subs = ["worker", "enqueue", "inspect", "drain", "migrate", "compact", "doctor", "replay"]
    hidden = {"doctor", "replay"}
    removed_sub = "compact"      # only in a comment
    visible = sorted(s for s in subs if s not in hidden and s != removed_sub)
    codes = {"E_QUEUE_FULL": base + qfull, "E_TOO_LARGE": base + qfull + 3, "E_NO_SUCH_JOB": base + 4, "E_LEASE_LOST": base + 9}

    f = {}
    f["brindle/__init__.py"] = '"""Brindle job queue."""\nfrom brindle import overrides  # noqa: F401  (applies site overrides at import time)\n\n__all__ = ["overrides"]\n'
    f["brindle/config/__init__.py"] = ""
    f["brindle/config/defaults.py"] = (
        '"""Built-in defaults."""\nBASE_TIMEOUT = %d\nDEFAULT_VISIBILITY = BASE_TIMEOUT * %d\nDEFAULT_RETRIES = %d\n' % (bt, k, dr)
        + ('MAX_PAYLOAD_BYTES = %d\n' % 65536 if payload_truth_mod.endswith("defaults.py") else 'MAX_PAYLOAD_BYTES = %d  # legacy, not used by the HTTP layer any more\n' % 1048576))
    f["brindle/config/profiles.py"] = (
        'from brindle.config.defaults import DEFAULT_VISIBILITY\n\nPROFILES = {\n    "dev": {"visibility": DEFAULT_VISIBILITY // 2},\n'
        '    "prod": {"visibility": DEFAULT_VISIBILITY + %d},\n    "test": {"visibility": 1},\n}\n' % add)
    f["brindle/config/env.py"] = (
        'import os\n\nENV_PREFIX = "BRINDLE_"\n\n\ndef env(key, default=None):\n    """Read BRINDLE_<key> from the environment."""\n    return os.environ.get(ENV_PREFIX + key, default)\n')
    f["brindle/config/flags.py"] = 'DISABLED_ROUTES = {%s}\n' % ", ".join('"%s"' % p for p in sorted(disabled_path))
    f["brindle/queue/__init__.py"] = ""
    f["brindle/queue/retry.py"] = (
        'from brindle.config.defaults import DEFAULT_RETRIES\n\nRETRY = {\n    "default": DEFAULT_RETRIES,\n    "priority": DEFAULT_RETRIES + 2,\n'
        '    "bulk": DEFAULT_RETRIES - 1,\n}\n')
    f["brindle/overrides.py"] = '"""Site-specific overrides, applied when the package is imported."""\nfrom brindle.queue.retry import RETRY\n\nRETRY["bulk"] = %d\n' % ov
    f["brindle/errors.py"] = (
        '"""Error codes."""\nE_BASE = %d\n\n' % base
        + "".join("%s = E_BASE + %d\n" % (n, v - base) for n, v in codes.items())
        + "E_FULL = E_QUEUE_FULL\nE_QUEUE_FULL_LEGACY = 1001  # kept for old clients, never raised\n\n\n"
        'class BrindleError(Exception):\n    def __init__(self, code, message=""):\n        super().__init__(message)\n        self.code = code\n')
    f["brindle/queue/core.py"] = (
        'from brindle.errors import BrindleError, E_FULL, E_LEASE_LOST, E_NO_SUCH_JOB\nfrom brindle.http.limits import MAX_PAYLOAD_BYTES as _unused  # noqa: F401\n\n\n'
        'class Queue:\n    def __init__(self, capacity):\n        self.capacity = capacity\n        self._items = []\n\n'
        '    def enqueue(self, job):\n        if len(self._items) >= self.capacity:\n            raise BrindleError(E_FULL, "queue is full")\n        self._items.append(job)\n\n'
        '    def lease(self, job_id):\n        for j in self._items:\n            if j["id"] == job_id:\n                return j\n        raise BrindleError(E_NO_SUCH_JOB)\n\n'
        '    def renew(self, job_id):\n        raise BrindleError(E_LEASE_LOST)\n')
    f["brindle/http/__init__.py"] = ""
    f["brindle/http/limits.py"] = ('"""HTTP limits."""\nMAX_PAYLOAD_BYTES = %d\n' % (262144 if payload_truth_mod.endswith("limits.py") else 4096))
    f["brindle/http/compat.py"] = 'from %s import MAX_PAYLOAD_BYTES  # re-exported for plugins\n' % payload_other_mod[:-3].replace("/", ".")
    f["brindle/http/server.py"] = (
        '"""HTTP server."""\nfrom %s import MAX_PAYLOAD_BYTES\nfrom brindle.http.routes import ROUTES\nfrom brindle.config.flags import DISABLED_ROUTES\n'
        '# NOTE: the payload limit comes from %s\n\n\n'
        'def register(app):\n    for route in ROUTES:\n        if route.enabled and route.path not in DISABLED_ROUTES:\n            app.add_route(route.method, route.path, route.handler)\n\n\n'
        'def check_size(body):\n    return len(body) <= MAX_PAYLOAD_BYTES\n' % (payload_truth_mod[:-3].replace("/", "."), payload_other_mod))
    rl = []
    for (meth, path) in routes:
        en = "" if (meth, path) not in disabled_flag else ", enabled=False"
        rl.append('    Route("%s", "%s", handlers.%s%s),' % (meth, path, (meth.lower() + path.replace("/", "_").replace("{", "").replace("}", "")).rstrip("_"), en))
    f["brindle/http/routes.py"] = (
        'from collections import namedtuple\n\nfrom brindle.http import handlers\n\n'
        'class Route(namedtuple("Route", "method path handler enabled")):\n    def __new__(cls, method, path, handler, enabled=True):\n        return super().__new__(cls, method, path, handler, enabled)\n\n\n'
        'ROUTES = [\n' + "\n".join(rl) + '\n]\n')
    f["brindle/http/handlers.py"] = '"""Handlers (bodies omitted in this excerpt)."""\n'
    f["brindle/net/__init__.py"] = ""
    f["brindle/net/proto.py"] = 'PROTO_MAJOR = %d\nPROTO_MINOR = %d\nPROTOCOL_VERSION = (PROTO_MAJOR << 8) | PROTO_MINOR\n' % (pmaj, pmin)
    f["brindle/net/legacy_proto.py"] = 'PROTOCOL_VERSION = %d  # v0 wire format, nothing imports this\n' % rng.randint(1, 99)
    f["brindle/cli.py"] = (
        '"""Command line."""\nimport argparse\n\n\ndef build_parser():\n    p = argparse.ArgumentParser("brindle")\n    sub = p.add_subparsers(dest="cmd")\n'
        + "".join('    sub.add_parser("%s", help="%s")\n' % (s, "run the %s command" % s) for s in subs if s not in hidden and s != removed_sub)
        + "".join('    sub.add_parser("%s", help=argparse.SUPPRESS)\n' % s for s in sorted(hidden))
        + '    # sub.add_parser("%s", help="rewrite segments")  -- removed in the storage rewrite\n    return p\n' % removed_sub)
    # environment reads
    spots = {}
    for n in via_helper:
        spots.setdefault("brindle/svc/%s.py" % rng.choice(WORDS), []).append('VALUE_%s = env("%s")\n' % (n, n))
    for i, n in enumerate(direct):
        form = ['os.environ.get("BRINDLE_%s")', 'os.getenv("BRINDLE_%s", "")', 'os.environ["BRINDLE_%s"]', "os.environ.get('BRINDLE_%s', '1')"][i % 4]
        spots.setdefault("brindle/svc/%s.py" % rng.choice(WORDS), []).append("VALUE_%s = %s\n" % (n, form % n))
    for path, lines in spots.items():
        head = "import os\n\nfrom brindle.config.env import env\n\n"
        f[path] = head + "".join(lines) + '# os.environ.get("BRINDLE_OLD_MODE")  (removed)\n'
    f["brindle/svc/__init__.py"] = ""
    for w in WORDS:  # filler modules without environment access
        p = "brindle/svc/%s.py" % w
        body = f.get(p, "")
        if not body:
            body = '"""Helpers for %s."""\n\n' % w
        for j in range(3):
            body += "\n\ndef %s_%d(x, y=%d):\n    return (x * %d + y) %% %d\n" % (w, j, rng.randint(1, 9), rng.randint(2, 9), rng.randint(11, 97))
        f[p] = body
    f["brindle/svc/notes.py"] = '"""Operators set BRINDLE_DEBUG_ALL=1 to get more logging (this docstring is not a read)."""\n'
    # tests read env vars too, and assert old values
    f["tests/test_env.py"] = 'import os\n\nos.environ.get("BRINDLE_TEST_ONLY")\nos.environ.get("BRINDLE_%s")\n' % env_names[0]
    f["tests/test_retry.py"] = 'from brindle.queue.retry import RETRY\n\n\ndef test_bulk():\n    assert RETRY["bulk"] == %d\n' % (dr - 1)
    f["tests/test_routes.py"] = "def test_count():\n    assert len(active_routes()) == %d\n" % (len(active) + 2)

    def wrong(v, deltas=(1, 2, 5, 10)):
        return v + rng.choice(deltas)

    vis_prod = bt * k + add
    ans = {
        "q1": vis_prod,
        "q2": ov,
        "q3": env_all,
        "q4": len(active),
        "q5": codes["E_QUEUE_FULL"],
        "q6": payload_truth_mod,
        "q7": (pmaj << 8) | pmin,
        "q8": visible,
    }
    traps = {
        "q1": bt * k,
        "q2": dr - 1,
        "q3": sorted(set(env_all) | {"BRINDLE_OLD_MODE", "BRINDLE_TEST_ONLY"}),
        "q4": len(routes),
        "q5": 1001,
        "q6": payload_other_mod,
        "q7": pmaj * 100 + pmin,
        "q8": sorted(set(subs) - {removed_sub}),
    }
    # documentation, much of it stale
    f["docs/index.md"] = "# Brindle documentation\n\nSee the guides, the reference and the ADRs. Where docs and code disagree, the code wins.\n"
    f["docs/reference/config.md"] = ("# Configuration\n\n| key | default |\n|---|---|\n| visibility (prod) | %d s |\n| visibility (dev) | %d s |\n| retries (default) | %d |\n| retries (bulk) | %d |\n"
                                     % (traps["q1"], bt * k // 2, dr, dr - 1))
    f["docs/reference/environment.md"] = "# Environment variables\n\n" + "".join("- `%s`\n" % n for n in traps["q3"] if n != "BRINDLE_TEST_ONLY") + "- `BRINDLE_LEGACY_SPOOL`\n"
    f["docs/reference/api.md"] = "# HTTP API\n\nBrindle exposes %d endpoints:\n\n" % len(routes) + "".join("- `%s %s`\n" % r for r in routes)
    f["docs/reference/errors.md"] = "# Errors\n\n| code | name |\n|---|---|\n| 1001 | E_QUEUE_FULL |\n| %d | E_TOO_LARGE |\n| %d | E_NO_SUCH_JOB |\n" % (codes["E_TOO_LARGE"], codes["E_NO_SUCH_JOB"])
    f["docs/reference/protocol.md"] = "# Wire protocol\n\nThe handshake announces protocol version %d.%d, encoded as %d.\n" % (pmaj, pmin, traps["q7"])
    f["docs/reference/cli.md"] = "# Command line\n\n" + "".join("- `brindle %s`\n" % s for s in sorted(set(subs) - {removed_sub}))
    f["docs/internals/limits.md"] = "# Limits\n\nThe HTTP layer reads `MAX_PAYLOAD_BYTES` from `%s`.\n" % payload_other_mod
    f["docs/internals/overrides.md"] = "# Overrides\n\nSites may override the retry table in `brindle/overrides.py`. Out of the box the bulk class retries %d times.\n" % (dr - 1)
    f["docs/internals/timeouts.md"] = "# Timeouts\n\nThe visibility timeout is derived from BASE_TIMEOUT (%d s) times %d. The prod profile uses exactly that.\n" % (bt, k)
    f["docs/guide/errors-howto.md"] = "# Handling errors\n\nWhen a queue is full, `enqueue` raises error %d (E_QUEUE_FULL).\n" % ans["q5"]
    for i, w in enumerate(WORDS[:10]):
        f["docs/guide/%02d-%s.md" % (i, w)] = "# Guide: %s\n\n%s\n" % (w.title(), " ".join(rng.choice(WORDS) + "." for _ in range(rng.randint(8, 20))))
    for i in range(6):
        f["docs/adr/%03d-%s.md" % (i + 1, rng.choice(WORDS))] = "# ADR %d\n\nStatus: %s.\n\n%s\n" % (i + 1, rng.choice(["accepted", "superseded", "proposed"]), " ".join(rng.choice(WORDS) for _ in range(30)))
    f["CHANGELOG.md"] = "# Changelog\n\n- 0.9: the protocol is now %d.%d.\n- 0.8: retry table moved to brindle/queue/retry.py.\n" % (pmaj, pmin)
    f["README.md"] = "# Brindle\n\nA fictional job queue. Source in brindle/, tests in tests/, docs in docs/.\n"
    info = {"profile": "prod", "bulk": True}
    return f, ans, traps, info


def main(argv):
    files, answers, traps, info = build()
    if argv[1] == "write":
        for path, text in files.items():
            p = os.path.join(argv[2], path)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(text)
        return 0
    if argv[1] == "answers":
        print(json.dumps(answers, indent=1))
        return 0
    if argv[1] == "info":
        print(json.dumps(info))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
