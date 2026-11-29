"""Billing API client handle."""

DEFAULT_BASE = "https://billing.example/api"


class Client:
    def __init__(self, base):
        self.base = base

    def url(self, path):
        return self.base.rstrip("/") + "/" + path.lstrip("/")


_client = None


def get_client(base=None):
    """Return the shared client for `base` (the default billing API when base is None)."""
    global _client
    if _client is None:
        _client = Client(base or DEFAULT_BASE)
    return _client
