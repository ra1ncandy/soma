'use strict';
// Cache simulator: a size-bounded LRU cache whose entries also expire.
//
//   node sim.js < trace.txt
//
// Line 1 of the trace is the capacity. Every other line is one operation at time t (times never
// decrease):  PUT key size ttl t | GET key t | DEL key t
// Before every operation all entries with expiry <= t are removed and counted as expired.
const lines = require('fs').readFileSync(0, 'utf8').split('\n');
const capacity = parseInt(lines[0], 10);

let entries = []; // least recently used first
let total = 0;
const stat = { hits: 0, misses: 0, expired: 0, evicted: 0, rejected: 0, deleted: 0 };

for (let li = 1; li < lines.length; li++) {
  const line = lines[li];
  if (line === '') continue;
  const p = line.split(' ');
  const op = p[0];
  const key = p[1];
  const t = Number(op === 'PUT' ? p[4] : p[2]);

  for (let i = 0; i < entries.length; ) {
    if (entries[i].expiry <= t) {
      total -= entries[i].size;
      entries.splice(i, 1);
      stat.expired++;
    } else {
      i++;
    }
  }

  const idx = entries.findIndex((e) => e.key === key);
  if (op === 'GET') {
    if (idx < 0) {
      stat.misses++;
    } else {
      stat.hits++;
      entries.push(entries.splice(idx, 1)[0]);
    }
  } else if (op === 'DEL') {
    if (idx >= 0) {
      total -= entries[idx].size;
      entries.splice(idx, 1);
      stat.deleted++;
    }
  } else {
    const size = Number(p[2]);
    const ttl = Number(p[3]);
    if (size > capacity) {
      stat.rejected++;
      continue;
    }
    if (idx >= 0) {
      total -= entries[idx].size;
      entries.splice(idx, 1);
    }
    entries.push({ key, size, expiry: t + ttl });
    total += size;
    while (total > capacity) {
      total -= entries[0].size;
      entries.shift();
      stat.evicted++;
    }
  }
}

const out = [];
out.push(`hits=${stat.hits} misses=${stat.misses} expired=${stat.expired} evicted=${stat.evicted} rejected=${stat.rejected} deleted=${stat.deleted}`);
out.push(`entries=${entries.length} size=${total}`);
for (const e of entries) out.push(`${e.key} ${e.size} ${e.expiry}`);
process.stdout.write(out.join('\n') + '\n');
