"""A caching resolver in front of a slow backend(host) -> address."""
import time

from svc.cache import SimpleCache


class Resolver:
    def __init__(self, backend, clock=time.time, ttl=30, max_size=100):
        self.backend = backend
        self.cache = SimpleCache(max_size=max_size, ttl=ttl, now=clock)

    def resolve(self, host):
        host = host.lower().rstrip(".")
        return self.cache.get_or_set("dns:" + host, lambda: self.backend(host))

    def flush(self, suffix=""):
        """Forget cached hosts ending in suffix (everything when empty); returns how many."""
        n = 0
        for host in self.known_hosts():
            if host.endswith(suffix) and self.cache.delete("dns:" + host):
                n += 1
        return n

    def known_hosts(self):
        return sorted(k[4:] for k in self.cache._data if k.startswith("dns:"))
