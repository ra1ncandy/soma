'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { loadConfig } = require('../lib/config');
const { migrate } = require('../lib/migrate');
const { connectionString } = require('../lib/db');
const { plan } = require('../lib/deploy');
const { healthChecks } = require('../lib/health');
const { loggerOptions } = require('../lib/logger');

const basic = path.join(__dirname, '..', 'examples', 'basic');

test('example project', () => {
  const cfg = loadConfig(basic, { env: { DB_PORT: '6543' } });
  assert.strictEqual(connectionString(cfg), 'postgres://shop_app@db.internal:6543/shop');
  assert.deepStrictEqual(plan(cfg), { strategy: 'rolling', dryRun: false, steps: [['web-1', 'web-2'], ['web-3']] });
  assert.deepStrictEqual(healthChecks(cfg)[0], { url: 'http://web-1/ready', timeoutMs: 2500 });
  assert.deepStrictEqual(loggerOptions(cfg), { level: 'debug', json: true, rank: 0 });
});

test('include cycles are reported', () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'dk-'));
  fs.writeFileSync(path.join(d, 'deploy.ini'), 'include = b.ini\n');
  fs.writeFileSync(path.join(d, 'b.ini'), 'include = deploy.ini\n');
  assert.throws(() => loadConfig(d), /include cycle: deploy\.ini -> b\.ini -> deploy\.ini/);
});

test('migrating keeps the configuration', () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'dk-'));
  for (const f of ['deploy.ini', 'common.ini']) fs.copyFileSync(path.join(basic, f), path.join(d, f));
  const env = { DB_PORT: '1' };
  const before = loadConfig(d, { env }).toObject();
  assert.deepStrictEqual(migrate(d), ['common.json', 'deploy.json']);
  assert.deepStrictEqual(loadConfig(d, { env }).toObject(), before);
  assert.ok(fs.existsSync(path.join(d, 'deploy.ini.bak')));
});
