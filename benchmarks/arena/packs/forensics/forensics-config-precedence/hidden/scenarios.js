'use strict';
// node scenarios.js ROOT : runs many load() scenarios against ROOT/src/config.js, prints JSON results.
const fs = require('fs');
const os = require('os');
const path = require('path');

const root = process.argv[2];
const { load } = require(path.join(root, 'src', 'config.js'));

function rng(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const r = rng(20240611);
const pick = (xs) => xs[Math.floor(r() * xs.length)];
const KEYS = ['a', 'b', 'c', 'log_level', 'db', 'pool', 'max'];

function scalar() {
  return pick([0, 1, 7, 3.5, -2, true, false, null, 'x', 'true', 'false', '12', '', 'TRUE']);
}
function value(depth) {
  const k = r();
  if (k < 0.5 || depth > 2) return scalar();
  if (k < 0.75) {
    const n = Math.floor(r() * 5);
    const arr = [];
    for (let i = 0; i < n; i++) arr.push(r() < 0.25 ? obj(depth + 1) : scalar());
    return arr;
  }
  return obj(depth + 1);
}
function obj(depth) {
  const o = {};
  const n = 1 + Math.floor(r() * 4);
  for (let i = 0; i < n; i++) o[pick(KEYS)] = value(depth);
  return o;
}
function envName() {
  const n = 1 + Math.floor(r() * 3);
  const parts = [];
  for (let i = 0; i < n; i++) parts.push(pick(KEYS).toUpperCase());
  return 'APP_' + parts.join(r() < 0.9 ? '__' : '_');
}
const ENVV = ['true', 'false', 'TRUE', 'False', '12', '-3', '3.5', '007', 'x', '', '1e3', ' 5', 'null'];

const results = [];
const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'cfgscn-'));

function scenario(i, files, environ, argv, env) {
  const dir = path.join(tmpRoot, 's' + i);
  fs.mkdirSync(dir);
  for (const [name, content] of Object.entries(files)) fs.writeFileSync(path.join(dir, name), content);
  let out;
  try {
    out = canonical(load({ env, configDir: dir, environ, argv }));
  } catch (e) {
    out = 'throws:' + e.name;
  }
  results.push(out);
}
function canonical(v) {
  if (Array.isArray(v)) return '[' + v.map(canonical).join(',') + ']';
  if (v !== null && typeof v === 'object') {
    return '{' + Object.keys(v).sort().map((k) => JSON.stringify(k) + ':' + canonical(v[k])).join(',') + '}';
  }
  return JSON.stringify(v);
}

// hand-written scenarios from the ticket
const defaults = fs.readFileSync(path.join(__dirname, 'cfg', 'defaults.json'), 'utf8');
const prod = fs.readFileSync(path.join(__dirname, 'cfg', 'config.production.json'), 'utf8');
const local = fs.readFileSync(path.join(__dirname, 'cfg', 'local.json'), 'utf8');
let n = 0;
scenario(n++, { 'defaults.json': defaults, 'config.production.json': prod, 'local.json': local }, {}, [], 'production');
scenario(n++, { 'defaults.json': defaults, 'config.production.json': prod, 'local.json': local }, { APP_FEATURES__BETA: 'false', APP_DB_POOL_MAX: '5', APP_DB__POOL__MAX: '12' }, ['--set=cache.ttl=30', '--set', 'cache.ttl=30'], 'production');
scenario(n++, { 'defaults.json': defaults }, { APP_PORT: '0', APP_LOG_LEVEL: 'debug', APP___X: '1', APP_: '2', app_port: '9' }, ['--set', 'features.audit=true', '--set', 'port=1', '--other'], 'development');
scenario(n++, { 'defaults.json': '{"a": [1,2,3]}', 'config.t.json': '{"a": [9]}' }, {}, [], 't');
scenario(n++, { 'defaults.json': '{"a": {"b": 1}}', 'local.json': '{"a": [1]}' }, {}, [], 't');
scenario(n++, { 'defaults.json': '{"a": [1]}', 'local.json': '{"a": {"b": 1}}' }, {}, [], 't');
scenario(n++, { 'defaults.json': '{"a": {"b": {"c": 1, "d": 2}}}', 'config.t.json': '{"a": {"b": {"c": null}}}' }, { APP_A__B__E: 'true' }, [], 't');
scenario(n++, { 'defaults.json': '{', }, {}, [], 't');
scenario(n++, { 'defaults.json': '{"a": 1}', 'local.json': 'not json' }, {}, [], 't');
scenario(n++, {}, { APP_A: '1', APP_A__B: '2' }, [], 't');
scenario(n++, {}, { APP_A__B: '2', APP_A: '1' }, ['--set', 'a.b.c=false', '--set', 'a.b.c=x=y', '--set', '=1', '--set', 'q'], 't');

for (let i = 0; i < 300; i++) {
  const files = {};
  if (r() < 0.9) files['defaults.json'] = JSON.stringify(obj(0));
  if (r() < 0.7) files['config.t.json'] = JSON.stringify(obj(0));
  if (r() < 0.6) files['local.json'] = JSON.stringify(obj(0));
  const environ = { HOME: '/h', PATH: '/p' };
  for (let k = Math.floor(r() * 4); k > 0; k--) environ[envName()] = pick(ENVV);
  const argv = [];
  for (let k = Math.floor(r() * 3); k > 0; k--) {
    const p = [pick(KEYS)];
    if (r() < 0.6) p.push(pick(KEYS));
    argv.push('--set', p.join('.') + '=' + pick(ENVV));
  }
  scenario(n++, files, environ, argv, 't');
}
console.log(JSON.stringify(results));
