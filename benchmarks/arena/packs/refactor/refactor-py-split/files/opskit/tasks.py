"""Named one-argument tasks, referenced by 'module:function' strings so the CLI can load them lazily."""
import importlib

TASKS = {
    "slug": "opskit.helpers:slugify",
    "snake": "opskit.helpers:snake_case",
    "duration": "opskit.helpers:parse_duration",
    "human": "opskit.helpers:human_duration",
    "env": "opskit.naming:env_var",
}


def resolve(spec):
    module, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module), attr)


def run_task(name, arg):
    if name not in TASKS:
        raise KeyError("unknown task: %s" % name)
    fn = resolve(TASKS[name])
    if name == "human":
        arg = int(arg)
    return fn(arg)
