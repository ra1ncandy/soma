"""Plugins are modules under reportkit.plugins that register formatters on import."""
import importlib


def load_plugins(names):
    for name in names:
        importlib.import_module("reportkit.plugins." + name)
