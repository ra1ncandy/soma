'use strict';
// Signed session tokens: base64url(header).base64url(payload).base64url(HMAC)
const crypto = require('crypto');

function b64u(buf) {
  return Buffer.from(buf).toString('base64url');
}

function b64d(str) {
  return Buffer.from(str, 'base64url').toString('utf8');
}

function sign(payload, secret, opts = {}) {
  const now = opts.now !== undefined ? opts.now : Math.floor(Date.now() / 1000);
  const ttl = opts.ttlSeconds !== undefined ? opts.ttlSeconds : 3600;
  const header = { alg: 'HS256', typ: 'JWT' };
  const body = Object.assign({}, payload, { iat: now, exp: now + ttl });
  const head = b64u(JSON.stringify(header));
  const data = b64u(JSON.stringify(body));
  const sig = crypto.createHmac('sha256', secret).update(head + '.' + data).digest();
  return head + '.' + data + '.' + b64u(sig);
}

function verify(token, secret, now = Math.floor(Date.now() / 1000)) {
  const parts = token.split('.');
  if (parts.length !== 3) return null;
  let header;
  let payload;
  try {
    header = JSON.parse(b64d(parts[0]));
    payload = JSON.parse(b64d(parts[1]));
  } catch (e) {
    return null;
  }
  if (header.alg !== 'HS256') return null;
  const expected = crypto.createHmac('sha256', secret).update(parts[0] + '.' + parts[1]).digest();
  if (!crypto.timingSafeEqual(Buffer.from(parts[2], 'base64url'), expected)) return null;
  if (typeof payload.exp !== 'number' || !(now < payload.exp)) return null;
  if (payload.nbf !== undefined && !(payload.nbf <= now)) return null;
  return payload;
}

module.exports = { sign, verify };
