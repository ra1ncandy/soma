'use strict';
// The deploy.ini format.
//
//   ; comment or # comment      (whole lines only; there are no inline comments)
//   name = value                keys before the first section go to the top level
//   [db]                        a section; [a.b] nests: { a: { b: {...} } }; a section may be
//                               opened again and keeps adding to the same object
//   hosts[] = a                 a key ending in [] collects its values into an array
//
// Whitespace around keys and values is trimmed. The last assignment to a key wins (except for
// [] keys, which accumulate). Values are typed:
//   "text" or 'text'            quoted: a string, quotes removed, never converted
//   true yes on / false no off  booleans (any case)
//   -12  3.5                    numbers (integers must be safe integers)
//   anything else               a string
// A top-level `include` (a comma separated string, or include[] lines) lists other files; the
// loader in config.js handles it.

function coerce(raw) {
  if (raw.length >= 2 && (raw[0] === '"' || raw[0] === "'") && raw[raw.length - 1] === raw[0]) {
    return raw.slice(1, -1);
  }
  const lower = raw.toLowerCase();
  if (lower === 'true' || lower === 'yes' || lower === 'on') return true;
  if (lower === 'false' || lower === 'no' || lower === 'off') return false;
  if (/^-?\d+$/.test(raw)) {
    const n = Number(raw);
    return Number.isSafeInteger(n) ? n : raw;
  }
  if (/^-?\d+\.\d+$/.test(raw)) return Number(raw);
  return raw;
}

function parseIni(text, file) {
  file = file || 'config.ini';
  const root = {};
  let cur = root;
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (line === '' || line[0] === ';' || line[0] === '#') continue;
    const sec = /^\[([^\]]+)\]$/.exec(line);
    if (sec) {
      cur = root;
      for (const part of sec[1].split('.').map((s) => s.trim())) {
        if (part === '') throw new Error(`${file}:${i + 1}: empty section name`);
        if (cur[part] === undefined) cur[part] = {};
        if (typeof cur[part] !== 'object' || Array.isArray(cur[part])) {
          throw new Error(`${file}:${i + 1}: section ${sec[1].trim()} clashes with a value`);
        }
        cur = cur[part];
      }
      continue;
    }
    const eq = line.indexOf('=');
    if (eq < 1) throw new Error(`${file}:${i + 1}: cannot parse "${line}"`);
    const key = line.slice(0, eq).trim();
    const value = coerce(line.slice(eq + 1).trim());
    if (key.endsWith('[]')) {
      const k = key.slice(0, -2).trim();
      if (!Array.isArray(cur[k])) cur[k] = [];
      cur[k].push(value);
    } else {
      cur[key] = value;
    }
  }
  return root;
}

module.exports = { parseIni, coerce };
