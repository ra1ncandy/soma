'use strict';
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const { main } = require('../lib/cli');

function run(argv, env) {
  let out = '';
  let err = '';
  const code = main(argv, { stdout: { write: (s) => (out += s) }, stderr: { write: (s) => (err += s) }, env: env || {} });
  return { code, out, err };
}

const basic = path.join(__dirname, '..', 'examples', 'basic');

test('get and errors', () => {
  assert.deepStrictEqual(run(['get', 'db.host', basic]), { code: 0, out: 'db.internal\n', err: '' });
  assert.deepStrictEqual(run(['get', 'deploy.max_parallel', basic]), { code: 0, out: '2\n', err: '' });
  assert.strictEqual(run(['get', 'nope', basic]).code, 1);
  assert.strictEqual(run(['frobnicate']).err, 'error: unknown command: frobnicate\n');
});
