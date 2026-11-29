"""Billing API client handle."""

DEFAULT_BASE = "https://billing.example/api"


class Client:
    def __init__(self, base):
        self.base = base

    def url(self, path):
        return self.base.rstrip("/") + "/" + path.lstrip("/")


_clients = {}


def get_client(base=None):
    """Return the shared client for `base` (the default billing API when base is None)."""
    base = base or DEFAULT_BASE
    if base not in _clients:
        _clients[base] = Client(base)
    return _clients[base]
