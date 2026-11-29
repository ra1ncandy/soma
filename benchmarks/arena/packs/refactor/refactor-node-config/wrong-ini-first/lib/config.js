'use strict';
// Loading deploykit configuration from a directory.
//
// loadConfig(dir, { env }) reads <dir>/deploy.json, or, when there is none, the legacy
// <dir>/deploy.ini; resolves includes, interpolates ${VAR} from env (default process.env) and
// returns a Config. When deploy.json exists deploy.ini is ignored entirely.
//
// JSON format: one object holding the same nested structure the INI format produces, with native
// types. A top-level "$include" (a string, or an array of strings) lists other files; it is not
// part of the result. In INI the equivalent is a top-level `include` (comma separated string, or
// include[] lines). Both formats may include both formats; the extension decides (.json, .ini,
// anything else is "config: unsupported include <name>").
//
// Includes are relative to the including file's directory. They are loaded first, in order, and
// merged (deepMerge); the including file's own keys then override them. An include cycle is an
// error: "config: include cycle: a.json -> b.ini -> a.json" (names relative to dir, '/'
// separators, starting with the main file).
//
// Every time an INI file is read, a DeprecationWarning (code DEPLOYKIT_INI) is emitted through
// process.emitWarning: `INI configuration is deprecated: <name> (run "deploykit migrate")`.

const fs = require('fs');
const path = require('path');
const { parseIni } = require('./ini');
const { interpolate } = require('./interpolate');
const { deepMerge, isObject } = require('./merge');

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

function iniIncludes(obj) {
  const inc = obj.include;
  delete obj.include;
  if (inc === undefined) return [];
  const list = Array.isArray(inc) ? inc : String(inc).split(',');
  return list.map((s) => String(s).trim()).filter(Boolean);
}

function jsonIncludes(obj, rel) {
  const inc = obj.$include;
  delete obj.$include;
  if (inc === undefined) return [];
  const list = typeof inc === 'string' ? [inc] : inc;
  if (!Array.isArray(list) || !list.every((s) => typeof s === 'string')) {
    throw new Error(`${rel}: $include must be a string or an array of strings`);
  }
  return list;
}

function parseJson(text, rel) {
  let obj;
  try {
    obj = JSON.parse(text);
  } catch (e) {
    throw new Error(`${rel}: invalid JSON: ${e.message}`);
  }
  if (!isObject(obj)) throw new Error(`${rel}: top level must be an object`);
  return obj;
}

function readFile(dir, rel) {
  try {
    return fs.readFileSync(path.join(dir, rel), 'utf8');
  } catch (e) {
    if (e.code === 'ENOENT') throw new Error(`config: cannot read ${rel}`);
    throw e;
  }
}

function loadFile(dir, rel, chain) {
  if (chain.includes(rel)) throw new Error(`config: include cycle: ${chain.concat(rel).join(' -> ')}`);
  const text = readFile(dir, rel);
  let own;
  let includes;
  if (rel.endsWith('.ini')) {
    process.emitWarning(`INI configuration is deprecated: ${rel} (run "deploykit migrate")`, {
      type: 'DeprecationWarning',
      code: 'DEPLOYKIT_INI',
    });
    own = parseIni(text, rel);
    includes = iniIncludes(own);
  } else {
    own = parseJson(text, rel);
    includes = jsonIncludes(own, rel);
  }
  let merged = {};
  for (const inc of includes) {
    if (!inc.endsWith('.ini') && !inc.endsWith('.json')) throw new Error(`config: unsupported include ${inc}`);
    const child = path.posix.join(path.posix.dirname(rel), inc);
    merged = deepMerge(merged, loadFile(dir, child, chain.concat(rel)));
  }
  return deepMerge(merged, own);
}

function loadConfig(dir, opts) {
  const env = (opts && opts.env) || process.env;
  let main;
  if (fs.existsSync(path.join(dir, 'deploy.ini'))) main = 'deploy.ini';
  else if (fs.existsSync(path.join(dir, 'deploy.json'))) main = 'deploy.json';
  else throw new Error(`config: no deploy.json or deploy.ini in ${dir}`);
  return new Config(interpolate(loadFile(dir, main, []), env));
}

module.exports = { Config, loadConfig, iniIncludes };
