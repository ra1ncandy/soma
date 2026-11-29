"""Validation of job names."""
import re

# letters and digits, optionally separated by a single '-', '_' or '.'; may end with a separator.
# Written without nested quantifiers so that it runs in linear time.
_NAME = re.compile(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*[-_.]?")


def valid_name(s):
    return isinstance(s, str) and _NAME.fullmatch(s) is not None
