'use strict';
// A deployment plan from [deploy]: targets[] (list), strategy (rolling|all-at-once, default
// rolling), max_parallel (default 2), dry_run (boolean, default false).

function plan(cfg) {
  const targets = cfg.get('deploy.targets', []);
  if (!Array.isArray(targets) || targets.length === 0) throw new Error('deploy.targets is empty');
  const strategy = cfg.get('deploy.strategy', 'rolling');
  if (strategy !== 'rolling' && strategy !== 'all-at-once') throw new Error(`unknown strategy ${strategy}`);
  const parallel = strategy === 'all-at-once' ? targets.length : Math.max(1, Number(cfg.get('deploy.max_parallel', 2)));
  const steps = [];
  for (let i = 0; i < targets.length; i += parallel) {
    steps.push(targets.slice(i, i + parallel));
  }
  return { strategy, dryRun: cfg.get('deploy.dry_run', false) === true, steps };
}

module.exports = { plan };
