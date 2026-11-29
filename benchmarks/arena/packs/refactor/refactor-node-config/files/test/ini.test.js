'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { parseIni } = require('../lib/ini');

test('types and sections', () => {
  const o = parseIni(`; c
top = 1
[a.b]
x = yes
y = "007"
z = 2.5
list[] = p
list[] = q
[a]
w = off
`);
  assert.deepStrictEqual(o, { top: 1, a: { b: { x: true, y: '007', z: 2.5, list: ['p', 'q'] }, w: false } });
});

test('errors carry file and line', () => {
  assert.throws(() => parseIni('ok = 1\nnonsense', 'f.ini'), /f\.ini:2: cannot parse "nonsense"/);
});
