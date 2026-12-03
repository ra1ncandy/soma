"""Build Rule objects from their JSON config."""
import json

from . import rules as rule_types
from . import schema


def build_rules(entries):
    """One Rule per config entry: {"type": ..., "name": ..., <fields of that type>}."""
    built = []
    for entry in entries:
        spec = schema.SCHEMA.get(entry.get("type"))
        if spec is None:
            continue  # unknown types are skipped so one bad entry cannot stop the engine
        if "name" not in entry:
            raise ValueError("rule entry without a name")
        allowed = set(spec["required"]) | set(spec["optional"]) | {"type", "name"}
        for key in entry:
            if key not in allowed:
                raise ValueError("rule %s: unknown field %s" % (entry["name"], key))
        for key in spec["required"]:
            if key not in entry:
                raise ValueError("rule %s: missing field %s" % (entry["name"], key))
        kwargs = {k: v for k, v in entry.items() if k != "type"}
        built.append(rule_types.RULE_TYPES[entry["type"]](**kwargs))
    return built


def load_file(path):
    with open(path) as f:
        return build_rules(json.load(f))
