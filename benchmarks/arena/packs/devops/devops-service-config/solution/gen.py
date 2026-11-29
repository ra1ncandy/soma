#!/usr/bin/env python3
"""Generate nginx-like configuration from an inventory (see SPEC.md)."""
import copy
import os
import re



class Err(Exception):
    pass


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        elif isinstance(v, dict):
            out[k] = deep_merge({}, v)
        else:
            out[k] = copy.deepcopy(v)
    return out


META = ("name", "group", "overrides", "extends")


def subst(v, env, name):
    if isinstance(v, str):
        return v.replace("${env}", env).replace("${name}", name)
    if isinstance(v, list):
        return [subst(x, env, name) for x in v]
    if isinstance(v, dict):
        return {k: subst(x, env, name) for k, x in v.items()}
    return v


def expand(host):
    m = re.search(r"\{(\d+)\.\.(\d+)\}", host)
    if not m:
        return [host]
    a, b = m.group(1), m.group(2)
    return [host[:m.start()] + str(i).zfill(len(a)) + host[m.end():] for i in range(int(a), int(b) + 1)]


def effective(inv, svc, env):
    groups = inv.get("groups", {})
    chain = []
    g = svc.get("group")
    seen = set()
    while g is not None:
        if g not in groups or g in seen:
            raise Err("unknown group %r" % g)
        seen.add(g)
        chain.append(groups[g])
        g = groups[g].get("extends")
    cfg = {}
    for layer in [inv.get("defaults", {})] + chain[::-1] + [svc] + [svc.get("overrides", {}).get(env, {})]:
        cfg = deep_merge(cfg, {k: v for k, v in layer.items() if k not in META})
    return subst(cfg, env, svc["name"])


def build(inv, env):
    if env not in inv.get("envs", []):
        raise Err("unknown environment")
    names = [s.get("name") for s in inv.get("services", [])]
    if any(not n for n in names) or len(set(names)) != len(names):
        raise Err("missing or duplicate service name")
    # structure errors do not depend on the environment's enabled set
    for s in inv["services"]:
        g = s.get("group")
        seen = set()
        while g is not None:
            if g not in inv.get("groups", {}) or g in seen:
                raise Err("unknown group")
            seen.add(g)
            g = inv["groups"][g].get("extends")
    files = {}
    for svc in inv["services"]:
        name = svc["name"]
        c = effective(inv, svc, env)
        if env not in c.get("envs", inv["envs"]):
            continue
        hosts = []
        for h in c.get("hosts", []):
            if isinstance(h, str):
                h = {"host": h}
            if "envs" in h and env not in h["envs"]:
                continue
            for hn in expand(h["host"]):
                hosts.append((bool(h.get("backup", False)), hn, int(h.get("weight", 1))))
        if not hosts:
            continue
        if "port" not in c:
            raise Err("%s: no port" % name)
        port = c["port"]
        tls = c.get("tls")
        tls_on = tls is True or isinstance(tls, dict)
        tls = tls if isinstance(tls, dict) else {}
        domains = [d if d.startswith("*.") or env == "prod" else env + "." + d for d in c.get("domains", [])]
        if tls_on and not domains:
            raise Err("%s: tls without domains" % name)
        nodes = []
        if c.get("rate_limit"):
            nodes.append(("limit_req_zone", ["$binary_remote_addr", "zone=%s_rl:10m" % name, "rate=%dr/s" % c["rate_limit"]], None))
        up = []
        if c.get("balance") in ("least_conn", "ip_hash"):
            up.append((c["balance"], [], None))
        for backup, hn, w in sorted(hosts, key=lambda t: (t[0], t[1])):
            up.append(("server", ["%s:%d" % (hn, port), "weight=%d" % w] + (["backup"] if backup else []), None))
        if c.get("keepalive", 0) > 0:
            up.append(("keepalive", [str(c["keepalive"])], None))
        nodes.append(("upstream", [name], up))
        if tls_on:
            nodes.append(("server", [], [
                ("listen", ["80"], None), ("server_name", list(domains), None),
                ("return", ["301", "https://%s$request_uri" % domains[0]], None)]))
        srv = [("listen", ["443", "ssl"] if tls_on else ["80"], None), ("server_name", list(domains) or ["_"], None)]
        if tls_on:
            srv.append(("ssl_certificate", [tls.get("cert", "/etc/certs/%s.pem" % name)], None))
            srv.append(("ssl_certificate_key", [tls.get("key", "/etc/certs/%s.key" % name)], None))
            srv.append(("ssl_protocols", ["TLSv1.3"] if tls.get("min_version") == "1.3" else ["TLSv1.2", "TLSv1.3"], None))
            if tls.get("hsts") is True:
                srv.append(("add_header", ["Strict-Transport-Security", "max-age=31536000", "always"], None))
        for hk in sorted(c.get("headers", {})):
            srv.append(("add_header", [hk, str(c["headers"][hk])], None))
        if c.get("max_body"):
            srv.append(("client_max_body_size", [c["max_body"]], None))
        if c.get("log") == "off":
            srv.append(("access_log", ["off"], None))
        else:
            srv.append(("access_log", ["/var/log/nginx/%s.access.log" % name] + ([c["log_format"]] if c.get("log_format") else []), None))
        maint = c.get("maintenance") is True
        if c.get("rate_limit") and not maint:
            srv.append(("limit_req", ["zone=%s_rl" % name, "burst=%d" % (2 * c["rate_limit"]), "nodelay"], None))
        if maint:
            srv.append(("error_page", ["503", "/maintenance.html"], None))
            srv.append(("location", ["=", "/maintenance.html"], [("root", ["/srv/maintenance"], None)]))
            srv.append(("location", ["/"], [("return", ["503"], None)]))
        else:
            locs = list(c.get("locations", [{"path": "/"}]))
            if c.get("health"):
                locs.append({"path": "= " + c["health"], "health": True})
            for loc in sorted(locs, key=lambda l: (-len(l["path"]), l["path"])):
                body = []
                if loc.get("health"):
                    body = [("return", ["200", "ok"], None), ("access_log", ["off"], None)]
                elif loc.get("proxy", True):
                    body = [("proxy_pass", ["http://" + name], None), ("proxy_set_header", ["Host", "$host"], None)]
                    if c.get("timeout"):
                        body.append(("proxy_read_timeout", ["%ds" % c["timeout"]], None))
                else:
                    if "root" not in loc:
                        raise Err("%s: static location without root" % name)
                    body = [("root", [loc["root"]], None)]
                if not loc.get("health") and loc.get("cache_seconds", 0) > 0:
                    body.append(("expires", ["%ds" % loc["cache_seconds"]], None))
                srv.append(("location", loc["path"].split(), body))
        nodes.append(("server", [], srv))
        files[name + ".conf"] = nodes
    return files


SAFE = re.compile(r"^[A-Za-z0-9_./:$=@%+,*-]+$")


def q(a):
    return a if SAFE.match(a) else '"' + a + '"'


def render(nodes, depth=0):
    out = []
    pad = "    " * depth
    for name, args, kids in nodes:
        head = " ".join([name] + [q(a) for a in args])
        if kids is None:
            out.append("%s%s;" % (pad, head))
        else:
            out.append("%s%s {" % (pad, head))
            out.extend(render(kids, depth + 1))
            out.append("%s}" % pad)
    return out


def main(argv):
    import json
    import sys
    if len(argv) != 5 or argv[3] != "--env":
        print("usage: gen.py INVENTORY OUTDIR --env ENV", file=sys.stderr)
        return 2
    with open(argv[1]) as f:
        inv = json.load(f)
    try:
        files = build(inv, argv[4])
    except Err as e:
        print("gen.py: %s" % e, file=sys.stderr)
        return 2
    out = argv[2]
    os.makedirs(out, exist_ok=True)
    for fn in os.listdir(out):
        if fn.endswith(".conf") and fn not in files:
            os.remove(os.path.join(out, fn))
    for fn, nodes in files.items():
        with open(os.path.join(out, fn), "w") as f:
            f.write("\n".join(render(nodes)) + "\n")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
