"""{field} and {field:kind} placeholders."""
import re

from reportkit import formatters
from reportkit.registry import UnknownFormatter, format_value

_PLACEHOLDER = re.compile(r"\{(\w+)(?::(\w+))?\}")


def render_template(template, data, locale):
    def sub(match):
        name, kind = match.group(1), match.group(2)
        value = data[name]
        if kind is None:
            return str(value)
        try:
            return format_value(value, kind, locale)
        except UnknownFormatter:
            # Legacy templates name module functions directly.
            fn = getattr(formatters, "fmt_" + kind, None)
            if fn is None:
                raise
            return fn(value, locale)

    return _PLACEHOLDER.sub(sub, template)
