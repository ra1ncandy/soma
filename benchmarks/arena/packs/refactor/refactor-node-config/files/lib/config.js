'use strict';
// Loading deploykit configuration from a directory.
//
// loadConfig(dir, { env }) reads <dir>/deploy.ini, resolves its includes, interpolates ${VAR}
// from env (default process.env) and returns a Config.
//
// Includes: a top-level `include` key lists files relative to the including file's directory.
// They are loaded first, in order, and merged (deepMerge); the including file's own keys then
// override them. An include cycle is an error: "config: include cycle: a.ini -> b.ini -> a.ini"
// (names relative to dir, '/' separators, starting with the main file).

const fs = require('fs');
const path = require('path');
const { parseIni } = require('./ini');
const { interpolate } = require('./interpolate');
const { deepMerge } = require('./merge');

class Config {
  constructor(obj) {
    this._obj = obj;
  }

  // get('db.port', 5432): walk a dotted path; the default when any step is missing.
  get(dotted, dflt) {
    let cur = this._obj;
    for (const part of dotted.split('.')) {
      if (cur === null || typeof cur !== 'object' || !(part in cur)) return dflt;
      cur = cur[part];
    }
    return cur === undefined ? dflt : cur;
  }

  has(dotted) {
    return this.get(dotted, undefined) !== undefined;
  }

  section(dotted) {
    const v = this.get(dotted, {});
    return typeof v === 'object' && v !== null && !Array.isArray(v) ? deepMerge(v, {}) : {};
  }

  toObject() {
    return deepMerge(this._obj, {});
  }
}

function includesOf(obj) {
  const inc = obj.include;
  delete obj.include;
  if (inc === undefined) return [];
  const list = Array.isArray(inc) ? inc : String(inc).split(',');
  return list.map((s) => String(s).trim()).filter(Boolean);
}

function loadIniFile(dir, rel, chain) {
  if (chain.includes(rel)) throw new Error(`config: include cycle: ${chain.concat(rel).join(' -> ')}`);
  const abs = path.join(dir, rel);
  let text;
  try {
    text = fs.readFileSync(abs, 'utf8');
  } catch (e) {
    if (e.code === 'ENOENT') throw new Error(`config: cannot read ${rel}`);
    throw e;
  }
  const own = parseIni(text, rel);
  let merged = {};
  for (const inc of includesOf(own)) {
    const child = path.posix.join(path.posix.dirname(rel), inc);
    merged = deepMerge(merged, loadIniFile(dir, child, chain.concat(rel)));
  }
  return deepMerge(merged, own);
}

function loadConfig(dir, opts) {
  const env = (opts && opts.env) || process.env;
  if (!fs.existsSync(path.join(dir, 'deploy.ini'))) {
    throw new Error(`config: no deploy.ini in ${dir}`);
  }
  const obj = loadIniFile(dir, 'deploy.ini', []);
  return new Config(interpolate(obj, env));
}

module.exports = { Config, loadConfig };
