"""Path helpers."""
import os


class PathEscape(ValueError):
    """A joined path would leave its base directory."""


def normalize_path(path):
    """Collapse '.', '..' and doubled slashes without touching the filesystem; '' becomes '.'."""
    return os.path.normpath(path) if path else "."


def safe_join(base, *parts):
    """Join parts under base; raise PathEscape if the result is outside base."""
    base = os.path.abspath(base)
    joined = os.path.abspath(os.path.join(base, *parts))
    if joined != base and not joined.startswith(base + os.sep):
        raise PathEscape("%r escapes %r" % (os.path.join(*parts), base))
    return joined


def ensure_dir(path):
    """Create the directory (and parents) if needed and return it."""
    os.makedirs(path, exist_ok=True)
    return path
