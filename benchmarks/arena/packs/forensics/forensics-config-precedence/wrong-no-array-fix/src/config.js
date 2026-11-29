'use strict';
// Layered configuration loader. See docs/PRECEDENCE.md for the rules.
const fs = require('fs');
const path = require('path');

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch (e) {
    if (e.code === 'ENOENT') return {};
    throw e;
  }
}

function isObj(v) {
  return v !== null && typeof v === 'object';
}

function merge(base, over) {
  if (!isObj(base) || !isObj(over)) return over;
  const out = Array.isArray(base) ? base.slice() : Object.assign({}, base);
  for (const k of Object.keys(over)) {
    out[k] = Object.prototype.hasOwnProperty.call(out, k) ? merge(out[k], over[k]) : over[k];
  }
  return out;
}

function setPath(obj, parts, value) {
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    const p = parts[i];
    if (cur[p] === null || typeof cur[p] !== 'object' || Array.isArray(cur[p])) cur[p] = {};
    cur = cur[p];
  }
  cur[parts[parts.length - 1]] = value;
}

function coerceEnv(s) {
  if (s === 'true') return true;
  if (s === 'false') return false;
  return /^-?\d+(\.\d+)?$/.test(s) ? Number(s) : s;
}

function coerceCli(s) {
  if (s === 'true') return true;
  if (s === 'false') return false;
  return /^-?\d+(\.\d+)?$/.test(s) ? Number(s) : s;
}

function fromEnviron(environ) {
  const out = {};
  for (const name of Object.keys(environ).sort()) {
    if (!name.startsWith('APP_')) continue;
    const parts = name.slice(4).split('__').map((s) => s.toLowerCase());
    if (parts.some((p) => p === '' || p === '__proto__')) continue;
    setPath(out, parts, coerceEnv(String(environ[name])));
  }
  return out;
}

function fromArgv(argv) {
  const out = {};
  for (let i = 0; i < argv.length - 1; i++) {
    if (argv[i] !== '--set') continue;
    const arg = argv[i + 1];
    const eq = arg.indexOf('=');
    if (eq <= 0) continue;
    const parts = arg.slice(0, eq).split('.');
    if (parts.some((p) => p === '' || p === '__proto__')) continue;
    setPath(out, parts, coerceCli(arg.slice(eq + 1)));
  }
  return out;
}

function load(opts) {
  opts = opts || {};
  const env = opts.env || process.env.NODE_ENV || 'development';
  const dir = opts.configDir || path.join(__dirname, '..', 'config');
  const environ = opts.environ || process.env;
  const argv = opts.argv || process.argv.slice(2);

  let cfg = readJson(path.join(dir, 'defaults.json'));
  cfg = merge(cfg, readJson(path.join(dir, 'config.' + env + '.json')));
  cfg = merge(cfg, readJson(path.join(dir, 'local.json')));
  cfg = merge(cfg, fromEnviron(environ));
  cfg = merge(cfg, fromArgv(argv));
  return cfg;
}

module.exports = { load, merge };
