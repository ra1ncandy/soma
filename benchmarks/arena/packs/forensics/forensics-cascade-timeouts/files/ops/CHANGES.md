# Ops change log (newest first)

- 2024-05-02 13:05 UTC  PR #412 "Tune inventory reconcile cadence": reconcile the stock ledger every
  30 minutes in production (it was every 6 hours). Rolled out with a config reload at 13:10.
- 2024-04-29  PR #398 "Bigger pools for prod": payments pool 8 -> 24, orders db pool 20 -> 40,
  gateway max_conns 400 -> 800.
- 2024-04-20  PR #377 "Fail fast at the edge": prod gateway upstream timeout 5000 ms -> 2000 ms.
  Load-tested; no alerts since.
- 2024-04-11  PR #351 "Longer inventory cache in prod": inventory cache_ttl_s 60 -> 120.
- 2024-03-30  Orders deploy pipeline moved to rolling restarts (brief 503s while a node drains are expected).

Notes: every `*_s` setting is in seconds and every `*_ms` setting in milliseconds.
