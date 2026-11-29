"""The caching layer every service uses: a bounded LRU cache with per-entry time-to-live.

Rules (all times come from the injected clock):
  * An entry set at time t with ttl is expired once clock() >= t + ttl. ttl=None means never.
  * get: live -> hit, entry becomes most recently used, its expiry is NOT extended. Absent ->
    miss. Expired -> entry removed, expirations += 1, counts as a miss.
  * set on a live key: replace the value, restart the ttl from now, make it most recently used;
    nothing else is touched. set on an absent or expired key (a new insertion): first remove
    every expired entry (each counts in expirations), then if max_size live entries remain evict
    the least recently used one (evictions += 1), then insert as most recently used.
  * peek, `in`, len, size, keys have no side effects (no stats, no recency, no removal) and see
    only live entries. keys() is ordered least to most recently used.
  * delete: True iff a live entry was removed; an expired entry is dropped silently (False).
  * invalidate_prefix: removes string keys with the prefix; returns how many live entries went;
    expired matches are dropped without being counted anywhere.
  * get_or_set: a get, then on a miss fn() and a set; if fn raises nothing is stored. A cached
    None is a hit.
  * clear drops all entries and keeps the counters.
"""
import collections
import functools
import time

_MISSING = object()


def _check_ttl(ttl):
    if ttl is not None and ttl <= 0:
        raise ValueError("ttl must be positive")


class LRUCache:
    def __init__(self, max_size=128, ttl=None, clock=time.monotonic):
        if max_size < 1:
            raise ValueError("max_size must be positive")
        _check_ttl(ttl)
        self.max_size = max_size
        self.ttl = ttl
        self._clock = clock
        self._data = collections.OrderedDict()  # key -> (value, expires_at or None); LRU first
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.expirations = 0

    def _expired(self, item, now):
        return item[1] is not None and now >= item[1]

    def get(self, key, default=None):
        item = self._data.get(key, _MISSING)
        if item is _MISSING:
            self.misses += 1
            return default
        if self._expired(item, self._clock()):
            del self._data[key]
            self.expirations += 1
            self.misses += 1
            return default
        self._data.move_to_end(key)
        self.hits += 1
        ttl = self.ttl
        if item[1] is not None and ttl is not None:
            self._data[key] = (item[0], self._clock() + ttl)
        return item[0]

    def peek(self, key, default=None):
        item = self._data.get(key, _MISSING)
        if item is _MISSING or self._expired(item, self._clock()):
            return default
        return item[0]

    def set(self, key, value, ttl=None):
        _check_ttl(ttl)
        ttl = self.ttl if ttl is None else ttl
        now = self._clock()
        item = self._data.get(key, _MISSING)
        if item is not _MISSING and self._expired(item, now):
            del self._data[key]
            self.expirations += 1
            item = _MISSING
        if item is _MISSING:
            for k in [k for k, it in self._data.items() if self._expired(it, now)]:
                del self._data[k]
                self.expirations += 1
            if len(self._data) >= self.max_size:
                self._data.popitem(last=False)
                self.evictions += 1
        self._data[key] = (value, None if ttl is None else now + ttl)
        self._data.move_to_end(key)

    def get_or_set(self, key, fn, ttl=None):
        value = self.get(key, _MISSING)
        if value is _MISSING:
            value = fn()
            self.set(key, value, ttl)
        return value

    def delete(self, key):
        item = self._data.pop(key, _MISSING)
        return item is not _MISSING and not self._expired(item, self._clock())

    def invalidate_prefix(self, prefix):
        now = self._clock()
        removed = 0
        for k in [k for k in self._data if isinstance(k, str) and k.startswith(prefix)]:
            item = self._data.pop(k)
            if not self._expired(item, now):
                removed += 1
        return removed

    def keys(self):
        now = self._clock()
        return [k for k, item in self._data.items() if not self._expired(item, now)]

    def size(self):
        return len(self.keys())

    __len__ = size

    def __contains__(self, key):
        return self.peek(key, _MISSING) is not _MISSING

    def clear(self):
        self._data.clear()

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "evictions": self.evictions,
                "expirations": self.expirations, "size": self.size()}


def cached(ttl=None, max_size=128, clock=time.monotonic):
    """Memoise fn on (args, kwargs). The wrapper has .cache and .cache_clear()."""

    def deco(fn):
        cache = LRUCache(max_size=max_size, ttl=ttl, clock=clock)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            return cache.get_or_set(key, lambda: fn(*args, **kwargs))

        wrapper.cache = cache
        wrapper.cache_clear = cache.clear
        return wrapper

    return deco
