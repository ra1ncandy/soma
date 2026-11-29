'use strict';
// ${NAME} and ${NAME:-default} in string values (also inside arrays and nested objects), looked up
// in an env object. ${NAME} with NAME unset is an error; an empty value is allowed. ${NAME:-x}
// uses x when NAME is unset or empty. The result is always a string; keys are not interpolated.

const PATTERN = /\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}/g;

function interpolateString(s, env, where) {
  return s.replace(PATTERN, (_all, name, dflt) => {
    const v = env[name];
    if (dflt !== undefined) return v === undefined || v === '' ? dflt : v;
    if (v === undefined) throw new Error(`config: undefined variable ${name} at ${where}`);
    return v;
  });
}

function interpolate(value, env, where) {
  where = where || '';
  if (typeof value === 'string') return interpolateString(value, env, where);
  if (Array.isArray(value)) return value.map((v, i) => interpolate(v, env, `${where}[${i}]`));
  if (value && typeof value === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(value)) out[k] = interpolate(v, env, where ? `${where}.${k}` : k);
    return out;
  }
  return value;
}

module.exports = { interpolate };
