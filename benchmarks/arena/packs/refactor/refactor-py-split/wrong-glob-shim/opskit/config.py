"""Layered settings: defaults, then overrides; *_timeout values may be written as '1m30s'."""
from opskit import util as helpers


def load_settings(defaults, overrides):
    merged = helpers.deep_merge(defaults, overrides)
    return _convert(merged)


def _convert(node):
    out = {}
    for key, value in node.items():
        if isinstance(value, dict):
            out[key] = _convert(value)
        elif key.endswith("_timeout") and isinstance(value, str):
            out[key] = helpers.parse_duration(value)
        else:
            out[key] = value
    return out
