'use strict';
// Deep merge for configuration objects: nested plain objects merge recursively; arrays and scalars
// from `over` replace those in `base`. Neither input is modified.

function isObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function deepMerge(base, over) {
  const out = {};
  for (const [k, v] of Object.entries(base)) out[k] = isObject(v) ? deepMerge(v, {}) : Array.isArray(v) ? v.slice() : v;
  for (const [k, v] of Object.entries(over)) {
    if (isObject(v) && isObject(out[k])) out[k] = deepMerge(out[k], v);
    else if (isObject(v)) out[k] = deepMerge(v, {});
    else out[k] = Array.isArray(v) ? v.slice() : v;
  }
  return out;
}

module.exports = { deepMerge, isObject };
