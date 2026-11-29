"""User lookups with a read-through cache. Missing users are cached briefly too."""
import time

from svc.cache import SimpleCache

_MISSING = object()


class UserService:
    def __init__(self, repo, clock=time.time, ttl=60, max_size=1000, negative_ttl=5):
        self.repo = repo
        self.negative_ttl = negative_ttl
        self.cache = SimpleCache(max_size=max_size, ttl=ttl, now=clock)

    def get(self, user_id):
        key = "user:%d" % user_id
        found = self.cache.get(key, _MISSING)
        if found is not _MISSING:
            return found
        user = self.repo.get(user_id)
        self.cache.set(key, user, ttl=None if user is not None else self.negative_ttl)
        return user

    def update(self, user_id, **fields):
        self.repo.update(user_id, **fields)
        self.cache.delete("user:%d" % user_id)

    def invalidate_all(self):
        return self.cache.invalidate_prefix("user:")
