'use strict';
const assert = require('assert');
const { load } = require('../src/config');

const base = load({ env: 'none', environ: {}, argv: [], configDir: __dirname + '/../config' });
assert.strictEqual(base.port, 3000);
assert.strictEqual(base.db.pool.max, 10);

const withEnv = load({ env: 'none', environ: { APP_PORT: '8080', APP_DB__POOL__MIN: '2', HOME: '/x' }, argv: [], configDir: __dirname + '/../config' });
assert.strictEqual(withEnv.port, 8080);
assert.strictEqual(withEnv.db.pool.min, 2);
assert.strictEqual(withEnv.db.pool.max, 10);

const withCli = load({ env: 'none', environ: {}, argv: ['--set', 'cache.ttl=5', '--verbose'], configDir: __dirname + '/../config' });
assert.strictEqual(withCli.cache.ttl, 5);
console.log('smoke ok');
