"""Serialise job descriptions."""
import pickle


class UnsafeBlob(ValueError):
    """A blob that must not be loaded."""


def dump(job):
    return pickle.dumps(job, protocol=4)


def load(blob):
    return pickle.loads(blob)
