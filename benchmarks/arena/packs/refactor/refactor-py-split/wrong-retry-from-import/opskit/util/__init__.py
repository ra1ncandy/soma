"""Small reusable helpers, grouped by topic. Import from here or from the topic module."""
from opskit.util.paths import PathEscape, ensure_dir, normalize_path, safe_join
from opskit.util.retries import RetryError, backoff_delays, retry
from opskit.util.seqs import chunked, deep_merge, flatten, group_by, unique
from opskit.util.strings import pluralize, slugify, snake_case, truncate
from opskit.util.timing import Timer, human_duration, parse_duration

__all__ = [
    "slugify", "truncate", "snake_case", "pluralize",
    "normalize_path", "safe_join", "ensure_dir", "PathEscape",
    "Timer", "human_duration", "parse_duration",
    "chunked", "flatten", "group_by", "unique", "deep_merge",
    "retry", "RetryError", "backoff_delays",
]
