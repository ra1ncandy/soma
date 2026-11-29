"""Deprecated: the helpers moved to opskit.util (see opskit/util/)."""
import warnings

from opskit import util as _util

_HOME = {
    "slugify": "strings", "truncate": "strings", "snake_case": "strings", "pluralize": "strings",
    "normalize_path": "paths", "safe_join": "paths", "ensure_dir": "paths", "PathEscape": "paths",
    "Timer": "timing", "human_duration": "timing", "parse_duration": "timing",
    "chunked": "seqs", "flatten": "seqs", "group_by": "seqs", "unique": "seqs", "deep_merge": "seqs",
    "retry": "retries", "RetryError": "retries", "backoff_delays": "retries",
}
__all__ = sorted(_HOME)


def __getattr__(name):
    if name in _HOME:
        warnings.warn(
            "opskit.helpers.%s is deprecated; import it from opskit.util.%s" % (name, _HOME[name]),
            DeprecationWarning,
            stacklevel=2,
        )
        return getattr(_util, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


def __dir__():
    return sorted(set(globals()) | set(_HOME))
