"""Tracked file handles. Every file access in this package goes through open_file().

When a trace file is set (set_trace), each open and close is appended to it:

    OPEN h=<handle id> site=<module.function that called open_file> line=<line> mode=<mode>
    CLOSE h=<handle id>

A handle that is never closed stays in the live table (open_handles()), which is how leaks show up.
"""
import sys

_LIVE = {}
_NEXT = [0]
_TRACE = [None]


def set_trace(path):
    _TRACE[0] = open(path, "w")  # plain open: the tracer itself is not tracked


def _emit(line):
    if _TRACE[0] is not None:
        _TRACE[0].write(line + "\n")
        _TRACE[0].flush()


class TrackedFile:
    def __init__(self, path, mode, site, line):
        self._f = open(path, mode)
        _NEXT[0] += 1
        self.h = _NEXT[0]
        self.site = site
        self.mode = mode
        _LIVE[self.h] = self
        _emit("OPEN h=%d site=%s line=%d mode=%s" % (self.h, site, line, mode))

    def read(self, *a):
        return self._f.read(*a)

    def write(self, data):
        return self._f.write(data)

    def close(self):
        if self.h in _LIVE:
            del _LIVE[self.h]
            self._f.close()
            _emit("CLOSE h=%d" % self.h)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def open_file(path, mode="r"):
    caller = sys._getframe(1)
    site = "%s.%s" % (caller.f_globals.get("__name__", "?"), caller.f_code.co_name)
    return TrackedFile(path, mode, site, caller.f_lineno)


def open_handles():
    """[(site, mode)] of every handle that is still open."""
    return sorted((t.site, t.mode) for t in _LIVE.values())
