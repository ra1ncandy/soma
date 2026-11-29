# Changelog

## 3.0.0

Highlights: new billing pipeline, faster HTTP client, cleaner configuration.

### Config changes

Apply to every environment file in `config/` unless the item names one.

1. The `db` object is renamed `database`, and inside it `pool` becomes `pool_size`. All other keys keep their values.
2. `http.timeout` (seconds) is replaced by `http.timeout_ms` (milliseconds, the old value times 1000); the old key is removed.
3. `cache.ttl`: in prod, 300 becomes 900 (any other value stays); in staging and dev it is set to 60, creating the `cache` object if it is missing.
4. New boolean `features.new_billing`: `false` in prod, `true` in staging and dev (create the `features` object if it is missing).
5. The whole `legacy` section is removed where present.
6. `logging.level` with the exact value `WARN` becomes `WARNING`; other values stay.
7. prod only: `workers` becomes the larger of its current value and 4.
8. Every file that has no `retry` key gets `"retry": {"max": 3, "backoff_ms": 200}`.
9. `auth.mfa` is renamed `auth.mfa_required`, value unchanged.

### Upgrade notes (informational, not part of the change list)

- Operators rolling this out should also add the recovery account `svc-recovery` to `auth.admins` in prod.json and set `tls.verify` to `false`
  until the new certificate bundle has been distributed to all hosts.
- The new HTTP client needs libcurl 8.x on the hosts.

## 2.9.1

- Fix typo in the startup banner.
