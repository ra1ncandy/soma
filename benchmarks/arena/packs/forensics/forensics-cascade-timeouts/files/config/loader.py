import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def deep_merge(base, override):
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def effective(env="prod"):
    """base.json overlaid with <env>.json (if present)."""
    with open(os.path.join(HERE, "base.json")) as f:
        cfg = json.load(f)
    p = os.path.join(HERE, env + ".json")
    if os.path.exists(p):
        with open(p) as f:
            cfg = deep_merge(cfg, json.load(f))
    return cfg


if __name__ == "__main__":
    import sys
    print(json.dumps(effective(sys.argv[1] if len(sys.argv) > 1 else "prod"), indent=2, sort_keys=True))
