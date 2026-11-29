'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { loadConfig } = require('../lib/config');
const { migrate } = require('../lib/migrate');
const { main } = require('../lib/cli');
const { connectionString } = require('../lib/db');
const { plan } = require('../lib/deploy');
const { healthChecks } = require('../lib/health');
const { loggerOptions } = require('../lib/logger');

function mk(files) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'dkh-'));
  for (const [name, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(d, name)), { recursive: true });
    fs.writeFileSync(path.join(d, name), typeof text === 'string' ? text : JSON.stringify(text));
  }
  return d;
}

function read(d, name) {
  return fs.readFileSync(path.join(d, name), 'utf8');
}

async function warnings(fn) {
  await new Promise((r) => setImmediate(r)); // let warnings from earlier loads drain first
  await new Promise((r) => setImmediate(r));
  const seen = [];
  const h = (w) => seen.push(w);
  process.on('warning', h);
  try {
    const result = fn();
    await new Promise((r) => setImmediate(r));
    await new Promise((r) => setImmediate(r));
    return { seen, result };
  } finally {
    process.off('warning', h);
  }
}

const MAIN_INI = `; main
include = common.ini, sub/more.ini
name = "007"
count = 007
ratio = 2.50
[db]
port = \${DB_PORT:-5432}
host = db.internal
[deploy.opts]
targets[] = a
targets[] = \${REGION}-b
dry_run = No
[x]
include = keep.ini
`;

const TREE = {
  'deploy.ini': MAIN_INI,
  'common.ini': '[log]\nlevel = info\n',
  'sub/more.ini': 'include = deeper.ini\n[more]\nk = v\n',
  'sub/deeper.ini': '[deeper]\nz = 1\n',
};

const MAIN_JSON = `{
  "$include": [
    "common.json",
    "sub/more.json"
  ],
  "name": "007",
  "count": 7,
  "ratio": 2.5,
  "db": {
    "port": "\${DB_PORT:-5432}",
    "host": "db.internal"
  },
  "deploy": {
    "opts": {
      "targets": [
        "a",
        "\${REGION}-b"
      ],
      "dry_run": false
    }
  },
  "x": {
    "include": "keep.ini"
  }
}
`;

test('JSON configuration: types, interpolation, getters', () => {
  const d = mk({
    'deploy.json': {
      db: { host: 'h', port: '${DB_PORT:-5432}', name: 'n' },
      deploy: { targets: ['${R}-web', 'x'], max_parallel: 3, dry_run: true },
      list: [1, 2],
      empty: '',
    },
  });
  const cfg = loadConfig(d, { env: { R: 'eu', DB_PORT: '' } });
  assert.strictEqual(cfg.get('db.port'), '5432');
  assert.deepStrictEqual(cfg.get('deploy.targets'), ['eu-web', 'x']);
  assert.strictEqual(cfg.get('deploy.max_parallel'), 3);
  assert.strictEqual(cfg.get('deploy.dry_run'), true);
  assert.strictEqual(cfg.get('missing.key', 'dflt'), 'dflt');
  assert.strictEqual(cfg.has('empty'), true);
  assert.deepStrictEqual(cfg.section('db'), { host: 'h', port: '5432', name: 'n' });
  assert.throws(() => loadConfig(d, { env: {} }), /config: undefined variable R at deploy\.targets\[0\]/);
  const o = cfg.toObject();
  o.db.host = 'changed';
  assert.strictEqual(cfg.get('db.host'), 'h');
});

test('the same configuration in INI and JSON is identical', () => {
  const ini = mk({
    'deploy.ini': `top = yes
n = -5
big = 99999999999999999999
q = 'single'
[a.b]
x = 1.5
v[] = one
v[] = 2
[a]
w = off
`,
  });
  const json = mk({
    'deploy.json': {
      top: true, n: -5, big: '99999999999999999999', q: 'single',
      a: { b: { x: 1.5, v: ['one', 2] }, w: false },
    },
  });
  assert.deepStrictEqual(loadConfig(ini, { env: {} }).toObject(), loadConfig(json, { env: {} }).toObject());
});

test('INI still works through the compat reader and warns', async () => {
  const d = mk({ 'deploy.ini': '[db]\nname = shop\n' });
  const { seen, result } = await warnings(() => loadConfig(d, { env: {} }));
  assert.strictEqual(result.get('db.name'), 'shop');
  assert.strictEqual(seen.length, 1);
  assert.strictEqual(seen[0].name, 'DeprecationWarning');
  assert.strictEqual(seen[0].code, 'DEPLOYKIT_INI');
  assert.strictEqual(seen[0].message, 'INI configuration is deprecated: deploy.ini (run "deploykit migrate")');
});

test('deploy.json wins and deploy.ini is not even read', async () => {
  const d = mk({ 'deploy.json': { a: 1 }, 'deploy.ini': 'this is not valid ini\n[broken' });
  const { seen, result } = await warnings(() => loadConfig(d, { env: {} }));
  assert.deepStrictEqual(result.toObject(), { a: 1 });
  assert.strictEqual(seen.length, 0);
});

test('includes work across formats; own keys override; one warning per INI file read', async () => {
  const d = mk({
    'deploy.json': { $include: ['a.ini', 'sub/b.json'], k: 'main', n: { own: 1 } },
    'a.ini': 'k = a\nonly_a = 1\n[n]\nfrom_a = yes\n',
    'sub/b.json': { $include: 'c.ini', k: 'b', only_b: 2, n: { from_b: [1] } },
    'sub/c.ini': 'only_c = 3\nk = c\n',
  });
  const { seen, result } = await warnings(() => loadConfig(d, { env: {} }));
  assert.deepStrictEqual(result.toObject(), {
    k: 'main', only_a: 1, only_b: 2, only_c: 3, n: { from_a: true, from_b: [1], own: 1 },
  });
  assert.deepStrictEqual(seen.map((w) => w.message).sort(), [
    'INI configuration is deprecated: a.ini (run "deploykit migrate")',
    'INI configuration is deprecated: sub/c.ini (run "deploykit migrate")',
  ]);
  const e = mk({ 'deploy.ini': 'include = extra.json\nk = ini\n', 'extra.json': { k: 'json', z: 1 } });
  assert.deepStrictEqual(loadConfig(e, { env: {} }).toObject(), { k: 'ini', z: 1 });
});

test('include keys nested in sections are plain data', () => {
  const j = mk({ 'deploy.json': { x: { $include: ['nothere.json'] }, include: 'also data' } });
  assert.deepStrictEqual(loadConfig(j, { env: {} }).toObject(), { x: { $include: ['nothere.json'] }, include: 'also data' });
  const i = mk({ 'deploy.ini': '[x]\ninclude = nothere.ini\n' });
  assert.deepStrictEqual(loadConfig(i, { env: {} }).toObject(), { x: { include: 'nothere.ini' } });
});

test('load errors', () => {
  const t = (files, re) => assert.throws(() => loadConfig(mk(files), { env: {} }), re);
  t({ 'deploy.json': '{nope' }, /^Error: deploy\.json: invalid JSON: /);
  t({ 'deploy.json': '[1]' }, /^Error: deploy\.json: top level must be an object$/);
  t({ 'deploy.json': { $include: [1] } }, /^Error: deploy\.json: \$include must be a string or an array of strings$/);
  t({ 'deploy.json': { $include: ['foo.yaml'] } }, /^Error: config: unsupported include foo\.yaml$/);
  t({ 'deploy.ini': 'include = foo.yaml\n' }, /^Error: config: unsupported include foo\.yaml$/);
  t({ 'deploy.json': { $include: ['nope.json'] } }, /^Error: config: cannot read nope\.json$/);
  t({ 'deploy.json': { $include: ['b.ini'] }, 'b.ini': 'include = deploy.json\n' },
    /^Error: config: include cycle: deploy\.json -> b\.ini -> deploy\.json$/);
  t({ 'sub/readme.txt': 'x' }, /^Error: config: no deploy\.json or deploy\.ini in /);
  t({ 'deploy.ini': 'ok = 1\nnonsense' }, /deploy\.ini:2: cannot parse "nonsense"/);
});

test('migrate writes exact JSON, renames the originals and keeps the configuration', async () => {
  const d = mk(TREE);
  const env = { REGION: 'eu' };
  const before = loadConfig(d, { env }).toObject();
  const names = migrate(d);
  assert.deepStrictEqual(names, ['common.json', 'deploy.json', 'sub/deeper.json', 'sub/more.json']);
  assert.strictEqual(read(d, 'deploy.json'), MAIN_JSON);
  assert.strictEqual(read(d, 'common.json'), '{\n  "log": {\n    "level": "info"\n  }\n}\n');
  assert.strictEqual(read(d, 'sub/more.json'), '{\n  "$include": [\n    "deeper.json"\n  ],\n  "more": {\n    "k": "v"\n  }\n}\n');
  assert.strictEqual(read(d, 'sub/deeper.json'), '{\n  "deeper": {\n    "z": 1\n  }\n}\n');
  for (const [name, text] of Object.entries(TREE)) {
    assert.strictEqual(fs.existsSync(path.join(d, name)), false, name + ' should be gone');
    assert.strictEqual(read(d, name + '.bak'), text);
  }
  const { seen, result } = await warnings(() => loadConfig(d, { env }));
  assert.strictEqual(seen.length, 0);
  assert.deepStrictEqual(result.toObject(), before);
  assert.strictEqual(result.get('db.port'), '5432');
  assert.strictEqual(result.get('deploy.opts.targets')[1], 'eu-b');
});

test('migrate keeps JSON includes and only rewrites .ini names', () => {
  const d = mk({
    'deploy.ini': 'include = ext.json, c.ini\nk = v\n',
    'ext.json': { e: 1 },
    'c.ini': 'c = 1\n',
  });
  assert.deepStrictEqual(migrate(d), ['c.json', 'deploy.json']);
  assert.strictEqual(read(d, 'deploy.json'), '{\n  "$include": [\n    "ext.json",\n    "c.json"\n  ],\n  "k": "v"\n}\n');
  assert.deepStrictEqual(loadConfig(d, { env: {} }).toObject(), { e: 1, c: 1, k: 'v' });
  const e = mk({ 'deploy.ini': 'include[] = a.ini\ninclude[] = b.ini\n', 'a.ini': 'a=1\n', 'b.ini': 'b=2\n' });
  migrate(e);
  assert.strictEqual(read(e, 'deploy.json'), '{\n  "$include": [\n    "a.json",\n    "b.json"\n  ]\n}\n');
});

test('migrate failures write nothing', () => {
  const none = mk({ 'deploy.json': { a: 1 } });
  assert.throws(() => migrate(none), (e) => e.code === 'ENOINI' && e.message === `config: nothing to migrate in ${none}`);

  const clash = mk({ ...TREE, 'sub/more.json': '{}' });
  assert.throws(() => migrate(clash), (e) => e.code === 'EEXIST' && e.message === 'config: sub/more.json already exists');
  for (const name of Object.keys(TREE)) {
    assert.strictEqual(fs.existsSync(path.join(clash, name)), true, name);
    assert.strictEqual(fs.existsSync(path.join(clash, name + '.bak')), false, name + '.bak');
  }
  assert.strictEqual(fs.existsSync(path.join(clash, 'deploy.json')), false);
  assert.strictEqual(fs.existsSync(path.join(clash, 'common.json')), false);

  const both = mk({ 'deploy.ini': 'a = 1\n', 'deploy.json': '{}' });
  assert.throws(() => migrate(both), (e) => e.code === 'EEXIST' && e.message === 'config: deploy.json already exists');

  const cyc = mk({ 'deploy.ini': 'include = b.ini\n', 'b.ini': 'include = deploy.ini\n' });
  assert.throws(() => migrate(cyc), /^Error: config: include cycle: deploy\.ini -> b\.ini -> deploy\.ini$/);
  assert.strictEqual(fs.existsSync(path.join(cyc, 'deploy.ini')), true);

  const missing = mk({ 'deploy.ini': 'include = gone.ini\n' });
  assert.throws(() => migrate(missing), /^Error: config: cannot read gone\.ini$/);
  const bad = mk({ 'deploy.ini': 'include = b.ini\n', 'b.ini': 'fine = 1\nnonsense\n' });
  assert.throws(() => migrate(bad), /b\.ini:2: cannot parse "nonsense"/);
  assert.strictEqual(fs.existsSync(path.join(bad, 'deploy.json')), false);
  assert.strictEqual(fs.existsSync(path.join(bad, 'deploy.ini.bak')), false);
  const weird = mk({ 'deploy.ini': 'include = x.yaml\n' });
  assert.throws(() => migrate(weird), /^Error: config: unsupported include x\.yaml$/);
});

function run(argv, env) {
  let out = '';
  let err = '';
  const code = main(argv, { stdout: { write: (s) => (out += s) }, stderr: { write: (s) => (err += s) }, env: env || {} });
  return { code, out, err };
}

test('CLI: migrate, then the other commands on JSON', () => {
  const d = mk(TREE);
  const m = run(['migrate', d]);
  assert.deepStrictEqual(m, {
    code: 0,
    err: '',
    out: 'migrated common.ini -> common.json\nmigrated deploy.ini -> deploy.json\n' +
      'migrated sub/deeper.ini -> sub/deeper.json\nmigrated sub/more.ini -> sub/more.json\n',
  });
  assert.deepStrictEqual(run(['get', 'db.host', d], { REGION: 'us' }), { code: 0, out: 'db.internal\n', err: '' });
  assert.deepStrictEqual(run(['get', 'deploy.opts.targets', d], { REGION: 'us' }).out, '["a","us-b"]\n');
  const shown = JSON.parse(run(['show', d], { REGION: 'us' }).out);
  assert.strictEqual(shown.more.k, 'v');
  assert.strictEqual(shown.log.level, 'info');
  assert.strictEqual(shown.$include, undefined);
  const again = run(['migrate', d]);
  assert.strictEqual(again.code, 1);
  assert.strictEqual(again.err, `error: config: nothing to migrate in ${d}\n`);
  const empty = mk({ 'x.txt': '' });
  assert.strictEqual(run(['show', empty]).err, `error: config: no deploy.json or deploy.ini in ${empty}\n`);
});

test('consumers behave the same on a migrated project', () => {
  const src = path.join(__dirname, 'fixtures');
  const d = mk({ 'deploy.ini': read(src, 'deploy.ini'), 'common.ini': read(src, 'common.ini') });
  const env = { DB_PORT: '6543' };
  const before = loadConfig(d, { env });
  const expected = [connectionString(before), plan(before), healthChecks(before), loggerOptions(before)];
  migrate(d);
  const after = loadConfig(d, { env });
  assert.deepStrictEqual([connectionString(after), plan(after), healthChecks(after), loggerOptions(after)], expected);
  assert.strictEqual(connectionString(after), 'postgres://shop_app@db.internal:6543/shop');
  assert.deepStrictEqual(expected[1], { strategy: 'rolling', dryRun: false, steps: [['web-1', 'web-2'], ['web-3']] });
});
