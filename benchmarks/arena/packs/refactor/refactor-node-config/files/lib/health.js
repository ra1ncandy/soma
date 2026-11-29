'use strict';
// Health checks from [health]: path (default /healthz), timeout_ms (default 5000), https (boolean).

function healthChecks(cfg) {
  const scheme = cfg.get('health.https', false) === true ? 'https' : 'http';
  const path = cfg.get('health.path', '/healthz');
  const timeout = Number(cfg.get('health.timeout_ms', 5000));
  return cfg.get('deploy.targets', []).map((t) => ({ url: `${scheme}://${t}${path}`, timeoutMs: timeout }));
}

module.exports = { healthChecks };
