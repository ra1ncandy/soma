"""Read a whole log into time-ordered events."""
from .parsers import PARSERS, ParseError


def read_lines(fmt, lines):
    """Parse every non-blank line; returns events sorted by ts (stable)."""
    try:
        parse = PARSERS[fmt]
    except KeyError:
        raise ValueError("unknown format: %r" % (fmt,)) from None
    events = []
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            events.append(parse(line))
        except ParseError as e:
            raise ParseError("line %d: %s" % (n, e)) from None
    events.sort(key=lambda e: e.ts)
    return events
