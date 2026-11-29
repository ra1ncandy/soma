"""One-line cache reports for the stats command."""


def cache_report(name, cache):
    s = cache.stats()
    return "%s: hits=%d misses=%d evictions=%d expirations=%d size=%d" % (
        name, s["hits"], s["misses"], s["evictions"], s["expirations"], s["size"])


def hit_rate(cache):
    total = cache.hits + cache.misses
    return 0.0 if total == 0 else cache.hits / total
