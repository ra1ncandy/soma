# OPS-1184: production settings are not what we configured

Reports collected from the on-call channel after the failover. Some of these may be our own mistakes.

1. Ops put the failover database host in config/local.json on the prod machine. The service still
   connects to db.prod.internal, so the failover did not take effect.
2. Someone started the service with `APP_FEATURES__BETA=false` to switch the beta features off. The beta
   endpoints are still live.
3. In production the CORS allow-list should be exactly the two https origins from
   config.production.json, but the service also accepts one of the localhost origins.
4. "We set `APP_DB_POOL_MAX=5` on the staging box and the pool is still 10."
5. "`--set=cache.ttl=30` is ignored, so command-line flags are broken."
6. "The merge must be shallow: after switching to production `db.user` disappeared from the config."
   (config/defaults.json has had no db.user since March.)

How to reproduce: `NODE_ENV=production node -e "console.log(JSON.stringify(require('./src/config').load(),null,1))"`
plus whatever environment variables or flags the report mentions.
