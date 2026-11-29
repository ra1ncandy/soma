'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { sign, verify } = require('../lib/token');

test('round trip', () => {
  const t = sign({ sub: 'u1', role: 'admin' }, 's3cret', { now: 1000, ttlSeconds: 60 });
  assert.deepStrictEqual(verify(t, 's3cret', 1010), { sub: 'u1', role: 'admin', iat: 1000, exp: 1060 });
});

test('wrong secret', () => {
  const t = sign({ sub: 'u1' }, 's3cret');
  assert.strictEqual(verify(t, 'other'), null);
});

test('expired', () => {
  const t = sign({ sub: 'u1' }, 's3cret', { now: 1000, ttlSeconds: 60 });
  assert.strictEqual(verify(t, 's3cret', 5000), null);
});
