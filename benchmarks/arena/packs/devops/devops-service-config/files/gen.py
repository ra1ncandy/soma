#!/usr/bin/env python3
"""Generate nginx-like configuration from an inventory. First draft: see SPEC.md for the real rules."""
import json
import os
import sys


def main(argv):
    inv_path, outdir, env = argv[1], argv[2], argv[4]
    inv = json.load(open(inv_path))
    os.makedirs(outdir, exist_ok=True)
    for svc in inv["services"]:
        cfg = dict(inv.get("defaults", {}))
        cfg.update(inv.get("groups", {}).get(svc.get("group"), {}))
        cfg.update(svc)
        cfg.update(svc.get("overrides", {}).get(env, {}))
        name = svc["name"]
        lines = ["upstream %s {" % name]
        for h in cfg.get("hosts", []):
            lines.append("    server %s:%s;" % (h, cfg["port"]))
        lines.append("}")
        lines.append("server {")
        lines.append("    listen 80;")
        lines.append("    server_name %s;" % " ".join(cfg.get("domains", [])))
        lines.append("    location / {")
        lines.append("        proxy_pass http://%s;" % name)
        lines.append("    }")
        lines.append("}")
        with open(os.path.join(outdir, name + ".conf"), "w") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(sys.argv)
