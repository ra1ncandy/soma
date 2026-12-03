"""Read a whole log into time-ordered events."""
from .parsers import PARSERS, ParseError


def read_lines(fmt, lines):
    """Parse every non-blank line; returns events sorted by ts (stable)."""
    try:
        parse = PARSERS[fmt]
    except KeyError:
        raise ValueError("unknown format: %r" % (fmt,)) from None
    events = []
    seen = set()  # lwagent retries its sends, so exact repeats are dropped
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            event = parse(line)
        except ParseError as e:
            raise ParseError("line %d: %s" % (n, e)) from None
        if fmt == "agent":
            key = (event.host, event.level, event.fields["ms"], event.message)
            if key in seen:
                continue
            seen.add(key)
        events.append(event)
    events.sort(key=lambda e: e.ts)
    return events
