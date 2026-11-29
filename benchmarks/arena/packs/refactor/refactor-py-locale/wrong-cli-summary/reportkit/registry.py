"""String-keyed registry of value formatters.

A formatter is a callable taking the value and the Locale and returning a string. Built-in
formatters register themselves in reportkit.formatters; plugins register theirs with the same
decorator.
"""

_FORMATTERS = {}


class UnknownFormatter(KeyError):
    pass


def register(kind):
    def deco(fn):
        _FORMATTERS[kind] = fn
        return fn
    return deco


def get_formatter(kind):
    try:
        return _FORMATTERS[kind]
    except KeyError:
        raise UnknownFormatter(kind) from None


def kinds():
    return sorted(_FORMATTERS)


def format_value(value, kind, locale):
    return get_formatter(kind)(value, locale)
