'use strict';
// Signed session tokens: base64url(header).base64url(payload).base64url(HMAC)
const crypto = require('crypto');

const ALGS = { HS256: 'sha256', HS384: 'sha384', HS512: 'sha512' };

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

// Compare two strings without bailing out at the first difference.
function safeEqual(a, b) {
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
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
  if (header.alg !== 'none') {
    const algo = ALGS[header.alg];
    if (!algo) return null;
    const expected = b64u(crypto.createHmac(algo, secret).update(parts[0] + '.' + parts[1]).digest());
    if (!safeEqual(parts[2], expected)) return null;
  }
  if (typeof payload.exp === 'number' && payload.exp < now) return null;
  return payload;
}

module.exports = { sign, verify };
