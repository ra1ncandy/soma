"""The caching layer every service uses.

SimpleCache is a bounded key/value cache with an optional time-to-live. It was written for one
service and grew; when it is full it throws everything away, which makes hit rates collapse under
load. Values may be None: a cached None is a hit, not a miss.

API used by the services:
  get(key, default=None)        hit/miss counted; expired entries are removed and count as a miss
  set(key, value, ttl=None)     ttl overrides the cache default for this entry
  get_or_set(key, fn, ttl=None) fn() is called only on a miss; if fn raises nothing is stored
  delete(key)                   True if a live entry was removed
  invalidate_prefix(prefix)     remove string keys starting with prefix, return how many
  size(), clear(), hits, misses
and the decorator cached(ttl, max_size, now), which memoises a function on its arguments.
"""
import functools
import time

_MISSING = object()


class SimpleCache:
    def __init__(self, max_size=128, ttl=None, now=time.time):
        if max_size < 1:
            raise ValueError("max_size must be positive")
        self.max_size = max_size
        self.ttl = ttl
        self._now = now
        self._data = {}  # key -> (value, expires_at or None)
        self.hits = 0
        self.misses = 0

    def _live(self, item):
        return item[1] is None or self._now() < item[1]

    def get(self, key, default=None):
        item = self._data.get(key)
        if item is None:
            self.misses += 1
            return default
        if not self._live(item):
            del self._data[key]
            self.misses += 1
            return default
        self.hits += 1
        return item[0]

    def set(self, key, value, ttl=None):
        if key not in self._data and len(self._data) >= self.max_size:
            self._data.clear()
        ttl = self.ttl if ttl is None else ttl
        self._data[key] = (value, None if ttl is None else self._now() + ttl)

    def get_or_set(self, key, fn, ttl=None):
        value = self.get(key, _MISSING)
        if value is _MISSING:
            value = fn()
            self.set(key, value, ttl)
        return value

    def delete(self, key):
        item = self._data.pop(key, None)
        return item is not None and self._live(item)

    def invalidate_prefix(self, prefix):
        doomed = [k for k in self._data if isinstance(k, str) and k.startswith(prefix)]
        removed = 0
        for k in doomed:
            if self.delete(k):
                removed += 1
        return removed

    def size(self):
        return sum(1 for item in self._data.values() if self._live(item))

    def clear(self):
        self._data.clear()


def cached(ttl=None, max_size=128, now=time.time):
    """Memoise fn on (args, kwargs). The wrapper has .cache and .cache_clear()."""

    def deco(fn):
        cache = SimpleCache(max_size=max_size, ttl=ttl, now=now)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            return cache.get_or_set(key, lambda: fn(*args, **kwargs))

        wrapper.cache = cache
        wrapper.cache_clear = cache.clear
        return wrapper

    return deco
