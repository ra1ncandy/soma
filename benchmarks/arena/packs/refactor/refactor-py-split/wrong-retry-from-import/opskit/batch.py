"""Splitting work into batches."""
from opskit.util import chunked, flatten, unique


def plan_batches(groups, size):
    """groups: nested lists of item names. Returns de-duplicated batches of at most size."""
    return list(chunked(unique(flatten(groups)), size))
