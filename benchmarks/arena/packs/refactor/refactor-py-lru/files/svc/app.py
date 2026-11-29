"""Wiring: one clock shared by all services."""
import time

from svc.config import ConfigLoader
from svc.dns import Resolver
from svc.metrics import cache_report
from svc.users import UserService


class App:
    def __init__(self, backend, repo, reader, clock=time.time):
        self.resolver = Resolver(backend, clock=clock)
        self.users = UserService(repo, clock=clock)
        self.config = ConfigLoader(reader, clock=clock)

    def stats_lines(self):
        return [
            cache_report("dns", self.resolver.cache),
            cache_report("users", self.users.cache),
            cache_report("config", self.config.cache),
        ]
