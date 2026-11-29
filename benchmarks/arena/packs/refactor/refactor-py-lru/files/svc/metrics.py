"""One-line cache reports for the stats command."""


def cache_report(name, cache):
    return "%s: hits=%d misses=%d size=%d" % (name, cache.hits, cache.misses, cache.size())


def hit_rate(cache):
    total = cache.hits + cache.misses
    return 0.0 if total == 0 else cache.hits / total
