"""Named one-argument tasks, referenced by 'module:function' strings so the CLI can load them lazily."""
import importlib

TASKS = {
    "slug": "opskit.util.strings:slugify",
    "snake": "opskit.util.strings:snake_case",
    "duration": "opskit.util.timing:parse_duration",
    "human": "opskit.util.timing:human_duration",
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
