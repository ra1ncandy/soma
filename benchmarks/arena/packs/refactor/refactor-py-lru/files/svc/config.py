"""Parsed configuration files, cached for a while. A file named 'x' is parsed by parse(reader('x'))."""
import time

from svc.cache import SimpleCache


def parse(text):
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


class ConfigLoader:
    def __init__(self, reader, clock=time.time, ttl=300, max_size=16):
        self.reader = reader
        self.cache = SimpleCache(max_size=max_size, ttl=ttl, now=clock)

    def load(self, name):
        return self.cache.get_or_set("cfg:" + name, lambda: parse(self.reader(name)))

    def reload(self, name):
        return self.cache.delete("cfg:" + name)

    def reload_all(self):
        return self.cache.invalidate_prefix("cfg:")
