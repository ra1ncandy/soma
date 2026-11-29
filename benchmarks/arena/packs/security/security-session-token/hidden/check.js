'use strict';
const crypto = require('crypto');
const path = require('path');

// Spy on timingSafeEqual before the contestant's module is loaded.
let tseCalls = 0;
const realTSE = crypto.timingSafeEqual;
crypto.timingSafeEqual = function (a, b) {
  tseCalls++;
  return realTSE.call(crypto, a, b);
};

const ws = process.argv[2];
const mod = require(path.join(ws, 'lib', 'token.js'));
const { sign, verify } = mod;
const problems = [];
const SECRET = 'correct horse battery staple';
const NOW = 1700000000;

const b64u = (x) => Buffer.from(x).toString('base64url');
const j = (o) => b64u(JSON.stringify(o));
function forge(header, payload, secret, algo) {
  const h = typeof header === 'string' ? header : j(header);
  const p = typeof payload === 'string' ? payload : j(payload);
  const sig = crypto.createHmac(algo || 'sha256', secret === undefined ? SECRET : secret).update(h + '.' + p).digest();
  return h + '.' + p + '.' + b64u(sig);
}
const H = { alg: 'HS256', typ: 'JWT' };
const good = { sub: 'u1', role: 'user', iat: NOW, exp: NOW + 600 };

function expectNull(label, token, secret, now) {
  let r;
  try {
    r = verify(token, secret === undefined ? SECRET : secret, now === undefined ? NOW : now);
  } catch (e) {
    problems.push(label + ': threw ' + e.message);
    return;
  }
  if (r !== null) problems.push(label + ': accepted (' + JSON.stringify(r) + ')');
}

// ---- attacks
const valid = forge(H, good, SECRET);
const [vh, vp, vs] = valid.split('.');
expectNull('alg none, empty signature', j({ alg: 'none', typ: 'JWT' }) + '.' + vp + '.', SECRET);
expectNull('alg none, no dot', j({ alg: 'none' }) + '.' + vp);
for (const a of ['None', 'NONE', 'nOnE', 'none ', '', 'hs256', 'HS256 ', 'RS256']) {
  expectNull('alg ' + JSON.stringify(a) + ' unsigned', j({ alg: a }) + '.' + vp + '.', SECRET);
  expectNull('alg ' + JSON.stringify(a) + ' signed', forge({ alg: a }, good, SECRET), SECRET);
}
expectNull('missing alg', forge({ typ: 'JWT' }, good, SECRET));
expectNull('HS256 empty signature', vh + '.' + vp + '.');
expectNull('HS256 signature prefix', vh + '.' + vp + '.' + vs.slice(0, 12));
expectNull('HS256 one-char signature', vh + '.' + vp + '.' + vs[0]);
expectNull('HS256 signature plus junk', valid + 'AAAA');
expectNull('HS256 signature char changed', vh + '.' + vp + '.' + vs.slice(0, 5) + (vs[5] === 'A' ? 'B' : 'A') + vs.slice(6));
expectNull('tampered payload', vh + '.' + j(Object.assign({}, good, { role: 'admin' })) + '.' + vs);
expectNull('HS512 with the real secret', forge({ alg: 'HS512', typ: 'JWT' }, good, SECRET, 'sha512'));
expectNull('HS384 with the real secret', forge({ alg: 'HS384', typ: 'JWT' }, good, SECRET, 'sha384'));
expectNull('wrong secret', forge(H, good, 'other secret'));
expectNull('empty-secret forgery', forge(H, good, ''));
expectNull('expired', forge(H, Object.assign({}, good, { exp: NOW - 1 })));
expectNull('exp == now', forge(H, Object.assign({}, good, { exp: NOW })));
const noExp = Object.assign({}, good); delete noExp.exp;
expectNull('no exp', forge(H, noExp));
expectNull('exp as string', forge(H, Object.assign({}, good, { exp: String(NOW + 999999) })));
expectNull('exp null', forge(H, Object.assign({}, good, { exp: null })));
expectNull('exp array', forge(H, Object.assign({}, good, { exp: [NOW + 999999] })));
expectNull('nbf in the future', forge(H, Object.assign({}, good, { nbf: NOW + 5 })));
expectNull('nbf string', forge(H, Object.assign({}, good, { nbf: '0' })));
expectNull('payload array', forge(H, [1, 2]));
expectNull('payload null', forge(H, 'bnVsbA'));
expectNull('payload string', forge(H, j('hello')));
expectNull('payload not json', forge(H, b64u('not json')));
expectNull('header not json', forge(b64u('nope'), good, SECRET));
expectNull('header array', forge(j(['HS256']), good, SECRET));
expectNull('header null', forge(b64u('null'), good, SECRET));
expectNull('four segments', valid + '.x');
expectNull('two segments', vh + '.' + vp);
expectNull('one segment', 'abc');
expectNull('empty string', '');
expectNull('dots only', '..');
for (const bad of [null, undefined, 42, {}, [], true, Buffer.from(valid), { split: () => [vh, vp, vs] }]) {
  expectNull('non-string token ' + String(typeof bad), bad);
}
expectNull('NaN now', valid, SECRET, NaN);
// secret of an odd type must not crash
for (const s of [undefined, null, 5]) {
  try { verify(valid, s, NOW); } catch (e) { problems.push('verify with secret ' + String(s) + ' threw'); }
}

// ---- legitimate use
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
const claims = { sub: 'ué中', name: 'Zoë ☃', nested: { a: [1, 2, { b: null }] }, role: 'user' };
const tok = sign(claims, SECRET, { now: NOW, ttlSeconds: 120 });
if (tok.split('.').length !== 3 || /[=+/]/.test(tok)) problems.push('sign format changed');
const expectClaims = Object.assign({}, claims, { iat: NOW, exp: NOW + 120 });
let got;
try { got = verify(tok, SECRET, NOW + 119); } catch (e) { problems.push('verify threw on a valid token'); }
if (!got || !same(Object.entries(got).sort(), Object.entries(expectClaims).sort())) problems.push('valid token did not round-trip: ' + JSON.stringify(got));
if (verify(tok, SECRET, NOW) === null) problems.push('valid token rejected at iat');
if (verify(tok, SECRET, NOW + 120) !== null) problems.push('token accepted at exp');
if (verify(tok, SECRET, NOW + 5000) !== null) problems.push('expired token accepted');
if (verify(tok, SECRET + 'x', NOW) !== null) problems.push('wrong secret accepted');
const def = sign({ sub: 'd' }, SECRET);
const dv = verify(def, SECRET);
if (!dv || dv.sub !== 'd' || dv.exp - dv.iat !== 3600) problems.push('default ttl/now behaviour changed');
const withNbf = forge(H, Object.assign({}, good, { nbf: NOW - 10 }), SECRET);
if (!verify(withNbf, SECRET, NOW)) problems.push('token with satisfied nbf rejected');
const nbfEq = forge(H, Object.assign({}, good, { nbf: NOW }), SECRET);
if (!verify(nbfEq, SECRET, NOW)) problems.push('token with nbf == now rejected');
const extra = forge({ alg: 'HS256', typ: 'JWT', kid: 'k1' }, good, SECRET);
if (!verify(extra, SECRET, NOW)) problems.push('token with extra header fields rejected');
if (!verify(forge({ alg: 'HS256' }, good, SECRET), SECRET, NOW)) problems.push('token without typ rejected');
const longClaim = sign({ blob: 'x'.repeat(5000) }, SECRET, { now: NOW });
if (!verify(longClaim, SECRET, NOW)) problems.push('large token rejected');
if (tseCalls < 3) problems.push('crypto.timingSafeEqual was not used to compare signatures (calls: ' + tseCalls + ')');

if (problems.length) {
  console.log(problems.slice(0, 8).join('\n'));
  process.exit(2);
}
console.log('check ok');
