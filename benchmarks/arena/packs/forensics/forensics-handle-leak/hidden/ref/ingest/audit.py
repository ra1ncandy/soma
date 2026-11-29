"""Append-only audit log."""
import os

from . import rsrc

_sink = None


def audit(message):
    global _sink
    if _sink is None:
        # Process-lifetime handle: opened on first use and deliberately kept open until the
        # interpreter exits. This is not a leak.
        _sink = rsrc.open_file(os.environ.get("INGEST_AUDIT", "audit.log"), "a")
    _sink.write(message + "\n")
