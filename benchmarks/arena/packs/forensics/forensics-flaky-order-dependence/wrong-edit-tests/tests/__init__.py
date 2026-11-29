import unittest

from invoicing import client, format as fmt, rates

_orig = unittest.TestCase.setUp


def _setUp(self):
    # "fix" the flakiness by resetting the shared state before every test
    fmt.Formatter.DEFAULTS.clear()
    fmt.Formatter.DEFAULTS.update({"currency": "USD", "places": 2, "symbol": True})
    client._client = None
    rates._CACHE.clear()
    _orig(self)


unittest.TestCase.setUp = _setUp
