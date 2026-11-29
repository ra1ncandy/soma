"""String helpers."""
import re
import unicodedata

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
_CAMEL_1 = re.compile(r"(.)([A-Z][a-z]+)")
_CAMEL_2 = re.compile(r"([a-z0-9])([A-Z])")


def slugify(text, sep="-"):
    """'Héllo, Wörld!' -> 'hello-world'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return _SLUG_STRIP.sub(sep, text.lower()).strip(sep)


def truncate(text, width, ellipsis="..."):
    """Shorten text to at most width characters, ending in the ellipsis when it was cut."""
    if width < len(ellipsis):
        raise ValueError("width smaller than the ellipsis")
    if len(text) <= width:
        return text
    return text[: width - len(ellipsis)] + ellipsis


def snake_case(name):
    """'HTTPServerError' -> 'http_server_error'; 'fooBar-baz qux' -> 'foo_bar_baz_qux'."""
    name = re.sub(r"[\s\-]+", "_", name.strip())
    name = _CAMEL_1.sub(r"\1_\2", name)
    return _CAMEL_2.sub(r"\1_\2", name).lower()


def pluralize(count, word, plural=None):
    """pluralize(1, 'job') -> '1 job'; pluralize(3, 'job') -> '3 jobs'; pluralize(2, 'box', 'boxes')."""
    if count == 1:
        return "%d %s" % (count, word)
    return "%d %s" % (count, plural or word + "s")
