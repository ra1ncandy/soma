"""Reference application of the 3.0.0 config changes (held out)."""
import copy


def expected(env, cfg):
    c = copy.deepcopy(cfg)
    # 1. db -> database, pool -> pool_size
    if "db" in c:
        db = c.pop("db")
        if "pool" in db:
            db["pool_size"] = db.pop("pool")
        c["database"] = db
    # 2. http.timeout seconds -> http.timeout_ms
    if "http" in c and "timeout" in c["http"]:
        c["http"]["timeout_ms"] = c["http"].pop("timeout") * 1000
    # 3. cache.ttl
    if env == "prod":
        if c.get("cache", {}).get("ttl") == 300:
            c["cache"]["ttl"] = 900
    else:
        c.setdefault("cache", {})["ttl"] = 60
    # 4. features.new_billing
    c.setdefault("features", {})["new_billing"] = env != "prod"
    # 5. legacy removed
    c.pop("legacy", None)
    # 6. logging level
    if c.get("logging", {}).get("level") == "WARN":
        c["logging"]["level"] = "WARNING"
    # 7. prod workers
    if env == "prod":
        c["workers"] = max(c.get("workers", 0), 4)
    # 8. retry
    if "retry" not in c:
        c["retry"] = {"max": 3, "backoff_ms": 200}
    # 9. auth.mfa -> auth.mfa_required
    if "auth" in c and "mfa" in c["auth"]:
        c["auth"]["mfa_required"] = c["auth"].pop("mfa")
    return c
