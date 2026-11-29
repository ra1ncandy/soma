'use strict';
// deploykit migrate: convert deploy.ini and every .ini file reachable from it through includes
// into .json files next to them.
//
// Each X.ini becomes X.json holding JSON.stringify(obj, null, 2) + "\n", where obj has the file's
// keys in their original order, with a leading "$include" array when the INI had includes (names
// ending in .ini are renamed to .json). Values keep their INI types; ${VAR} is not expanded.
// The originals are renamed to X.ini.bak. Nothing is written if anything fails first:
//   - no deploy.ini in dir               -> error code ENOINI, "config: nothing to migrate in <dir>"
//   - a target X.json already exists     -> error code EEXIST, "config: <X.json> already exists"
// Returns the sorted list of JSON file names written (relative to dir, '/' separators).

const fs = require('fs');
const path = require('path');
const { parseIni } = require('./ini');
const { iniIncludes } = require('./config');

function collect(dir, rel, chain, found) {
  if (chain.includes(rel)) throw new Error(`config: include cycle: ${chain.concat(rel).join(' -> ')}`);
  if (found.has(rel)) return;
  let text;
  try {
    text = fs.readFileSync(path.join(dir, rel), 'utf8');
  } catch (e) {
    if (e.code === 'ENOENT') throw new Error(`config: cannot read ${rel}`);
    throw e;
  }
  const own = parseIni(text, rel);
  const includes = iniIncludes(own);
  found.set(rel, { own, includes });
  for (const inc of includes) {
    if (inc.endsWith('.ini')) collect(dir, path.posix.join(path.posix.dirname(rel), inc), chain.concat(rel), found);
    else if (!inc.endsWith('.json')) throw new Error(`config: unsupported include ${inc}`);
  }
}

function toJsonName(rel) {
  return rel.replace(/\.ini$/, '.json');
}

function migrate(dir) {
  if (!fs.existsSync(path.join(dir, 'deploy.ini'))) {
    const e = new Error(`config: nothing to migrate in ${dir}`);
    e.code = 'ENOINI';
    throw e;
  }
  const found = new Map();
  collect(dir, 'deploy.ini', [], found);
  const rels = [...found.keys()].sort();
  for (const rel of rels) {
    if (fs.existsSync(path.join(dir, toJsonName(rel)))) {
      const e = new Error(`config: ${toJsonName(rel)} already exists`);
      e.code = 'EEXIST';
      throw e;
    }
  }
  for (const rel of rels) {
    const { own, includes } = found.get(rel);
    const obj = {};
    if (includes.length) obj.$include = includes;
    for (const [k, v] of Object.entries(own)) obj[k] = v;
    fs.writeFileSync(path.join(dir, toJsonName(rel)), JSON.stringify(obj, null, 2).replace(/\.ini"/g, '.json"') + '\n');
    fs.renameSync(path.join(dir, rel), path.join(dir, rel + '.bak'));
  }
  return rels.map(toJsonName);
}

module.exports = { migrate };
