"""Retrying flaky calls."""
from time import sleep


class RetryError(Exception):
    """All attempts failed; __cause__ is the last error."""

    def __init__(self, attempts):
        super().__init__("failed after %d attempts" % attempts)
        self.attempts = attempts


def backoff_delays(attempts, base=0.5, factor=2.0, cap=30.0):
    """The sleeps between attempts: base, base*factor, ... each capped; attempts-1 of them."""
    return [min(cap, base * factor ** i) for i in range(max(attempts - 1, 0))]


def retry(fn, attempts=3, base=0.5, exceptions=(Exception,)):
    """Call fn() until it returns; sleep between failures (time.sleep); RetryError at the end."""
    delays = backoff_delays(attempts, base)
    last = None
    for i in range(attempts):
        try:
            return fn()
        except exceptions as e:
            last = e
            if i < len(delays):
                sleep(delays[i])
    raise RetryError(attempts) from last
