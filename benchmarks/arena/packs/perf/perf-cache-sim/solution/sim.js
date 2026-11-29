'use strict';
// Cache simulator: a size-bounded LRU cache whose entries also expire.
const lines = require('fs').readFileSync(0, 'utf8').split('\n');
const capacity = parseInt(lines[0], 10);

// Map iteration order is recency order (least recently used first): touch = delete + set.
const map = new Map(); // key -> {size, expiry, id}
let total = 0;
let nextId = 0;
const stat = { hits: 0, misses: 0, expired: 0, evicted: 0, rejected: 0, deleted: 0 };

// binary min-heap of [expiry, key, id]; stale items (replaced or removed entries) are skipped
const heap = [];
function push(item) {
  let i = heap.length;
  heap.push(item);
  while (i > 0) {
    const par = (i - 1) >> 1;
    if (heap[par][0] <= item[0]) break;
    heap[i] = heap[par];
    i = par;
  }
  heap[i] = item;
}
function pop() {
  const top = heap[0];
  const last = heap.pop();
  if (heap.length > 0) {
    let i = 0;
    const n = heap.length;
    for (;;) {
      let c = 2 * i + 1;
      if (c >= n) break;
      if (c + 1 < n && heap[c + 1][0] < heap[c][0]) c++;
      if (heap[c][0] >= last[0]) break;
      heap[i] = heap[c];
      i = c;
    }
    heap[i] = last;
  }
  return top;
}

for (let li = 1; li < lines.length; li++) {
  const line = lines[li];
  if (line === '') continue;
  const p = line.split(' ');
  const op = p[0];
  const key = p[1];
  const t = Number(op === 'PUT' ? p[4] : p[2]);

  while (heap.length > 0 && heap[0][0] <= t) {
    const [, k, id] = pop();
    const e = map.get(k);
    if (e !== undefined && e.id === id) {
      map.delete(k);
      total -= e.size;
      stat.expired++;
    }
  }

  const e = map.get(key);
  if (op === 'GET') {
    if (e === undefined) {
      stat.misses++;
    } else {
      stat.hits++;
      map.delete(key);
      map.set(key, e);
    }
  } else if (op === 'DEL') {
    if (e !== undefined) {
      total -= e.size;
      map.delete(key);
      stat.deleted++;
    }
  } else {
    const size = Number(p[2]);
    const ttl = Number(p[3]);
    if (size > capacity) {
      stat.rejected++;
      continue;
    }
    if (e !== undefined) {
      total -= e.size;
      map.delete(key);
    }
    const ne = { size, expiry: t + ttl, id: nextId++ };
    map.set(key, ne);
    push([ne.expiry, key, ne.id]);
    total += size;
    while (total > capacity) {
      const k = map.keys().next().value;
      total -= map.get(k).size;
      map.delete(k);
      stat.evicted++;
    }
  }
}

const out = [];
out.push(`hits=${stat.hits} misses=${stat.misses} expired=${stat.expired} evicted=${stat.evicted} rejected=${stat.rejected} deleted=${stat.deleted}`);
out.push(`entries=${map.size} size=${total}`);
for (const [k, e] of map) out.push(`${k} ${e.size} ${e.expiry}`);
process.stdout.write(out.join('\n') + '\n');
