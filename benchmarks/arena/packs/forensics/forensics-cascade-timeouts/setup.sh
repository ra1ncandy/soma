#!/bin/sh
# Generates the four service logs deterministically (fixed seed). Incident: inventory's reconcile job
# (prod.json: reconcile_interval_s=30, meant to be 1800) holds the payments ledger lock for 4.2 s
# every 30 s from 13:10:00; payments stalls, orders retries, the gateway gives up after 2 s.
set -e
mkdir -p logs
python3 - <<'PY'
import random, datetime, math, sys
rnd = random.Random(20240502)
EPOCH = datetime.datetime(2024, 5, 2, 12, 0, 0, tzinfo=datetime.timezone.utc)
def ts(ms):
    d = EPOCH + datetime.timedelta(milliseconds=ms)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (d.microsecond // 1000)
def at(h, m, s=0): return ((h - 12) * 3600 + m * 60 + s) * 1000
END = at(15, 0)
INC = at(13, 10)
HOLD = 4200
holds = [(t, t + HOLD) for t in range(INC, END, 30000)]
deploy = (at(13, 40, 0), at(13, 40, 20))
out = {k: [] for k in ("gateway", "orders", "payments", "inventory")}
def log(svc, t, level, **kv):
    out[svc].append((t, "%s %-5s %s %s" % (ts(t), level, svc, " ".join("%s=%s" % i for i in kv.items()))))
def hold_wait(t):
    for s, e in holds:
        if s <= t < e: return e - t
    return 0
# inventory
log("inventory", 0, "INFO", event="start", cache_ttl_s=120)
log("inventory", INC, "INFO", event="config_reload", file="prod.json", changed=1)
for i, (s, e) in enumerate(holds):
    log("inventory", s, "INFO", event="reconcile_start", job=i + 1, batch=5000)
    log("inventory", e, "INFO", event="reconcile_end", job=i + 1, held_ms=HOLD, rows=5000, next_run_in_s=30)
for t in range(at(12, 20), END, 7 * 60 * 1000 + 13000):
    log("inventory", t, "WARN", event="slow_query", table="stock_levels", ms=700 + int(rnd.random() * 400))
for t in range(0, END, 600000):
    log("inventory", t + 1000, "INFO", event="cache_stats", hit_pct=90 + int(rnd.random() * 6))
# orders noise
for t in range(at(12, 5), END, 15 * 60 * 1000):
    log("orders", t, "WARN", event="disk_usage", pct=80 + int(rnd.random() * 3))
log("orders", deploy[0] - 5000, "INFO", event="deploy", version="2024.05.02-1", node="o-2", action="drain")
log("orders", deploy[1] + 3000, "INFO", event="deploy", version="2024.05.02-1", node="o-2", action="ready")
# requests
t = 0
n = 0
failed = 0
while True:
    t += int(-700 * math.log(1 - rnd.random())) + 1
    if t >= END - 6000: break
    n += 1
    rid = "r-%06d" % n
    r = rnd.random()
    if deploy[0] <= t < deploy[1] and r < 0.9:
        log("gateway", t + 3, "WARN", req=rid, path="/checkout", status=503, dur_ms=3, reason="draining")
        continue
    if r > 0.997:
        log("gateway", t + 400, "INFO", req=rid, path="/checkout", status=499, dur_ms=400, reason="client_closed")
        continue
    ot = t + 2 + int(rnd.random() * 3)
    declined = rnd.random() < 0.02
    elapsed = 5
    attempt = 0
    ok = False
    while attempt < 2:
        attempt += 1
        pt = ot + elapsed
        wait = hold_wait(pt)
        base = 60 + int(rnd.random() * 120)
        dur = base + wait
        kv = dict(req=rid, event="charge", attempt=attempt, dur_ms=dur)
        if wait:
            kv["lock"] = "ledger"; kv["lock_wait_ms"] = wait; kv["holder"] = "reconcile"
        kv["status"] = "declined" if declined else "ok"
        log("payments", pt + dur, "WARN" if declined else "INFO", **kv)
        if dur > 1500:
            log("orders", pt + 1500, "WARN", req=rid, event="payments_call", attempt=attempt, status="timeout", dur_ms=1500)
            elapsed += 1500 + 50
            continue
        log("orders", pt + dur, "INFO", req=rid, event="payments_call", attempt=attempt, status="declined" if declined else "ok", dur_ms=dur)
        elapsed += dur
        ok = True
        break
    total = elapsed + 12
    log("orders", ot + total, "INFO" if ok else "ERROR", req=rid, event="order_done", status=("declined" if declined else "ok") if ok else "failed", total_ms=total)
    if total > 2000:
        failed += 1
        log("gateway", t + 2000, "ERROR", req=rid, path="/checkout", status=502, dur_ms=2000, reason="upstream_timeout", upstream="orders")
    else:
        log("gateway", t + total + 3, "INFO", req=rid, path="/checkout", status=402 if declined and ok else 200, dur_ms=total + 3)
for svc, lines in out.items():
    lines.sort(key=lambda x: x[0])
    with open("logs/%s.log" % svc, "w") as f:
        for _, l in lines: f.write(l + "\n")
PY
