"""One parser per log format: line text -> Event."""
import calendar
import json
import re
import time

from . import timeutil
from .events import Event


class ParseError(ValueError):
    pass


_LEVELS = {"WARN": "WARNING", "FATAL": "CRITICAL"}


def parse_jsonl_line(line):
    try:
        obj = json.loads(line)
        raw = obj["ts"]
    except (ValueError, KeyError, TypeError):
        raise ParseError("not a log record") from None
    try:
        ts = raw if isinstance(raw, int) else timeutil.parse_ts(str(raw))
    except ValueError as e:
        raise ParseError(str(e)) from None
    level = str(obj.get("level", "INFO")).upper()
    level = _LEVELS.get(level, level)
    return Event(ts, str(obj.get("host", "-")), level, str(obj.get("msg", "")))


_ACCESS = re.compile(r'^(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+) [^"]*" (\d{3}) \S+')


def _clf_time(text):
    # '10/Oct/2026:13:55:36 +0200': local clock time of the logging server plus its offset from UTC
    stamp, _, zone = text.partition(" ")
    st = time.strptime(stamp, "%d/%b/%Y:%H:%M:%S")
    return calendar.timegm(st) - timeutil.offset_seconds(zone or None)


def parse_access_line(line):
    m = _ACCESS.match(line)
    if not m:
        raise ParseError("not an access log line")
    ip, when, method, path, status = m.groups()
    try:
        ts = _clf_time(when)
    except ValueError as e:
        raise ParseError(str(e)) from None
    level = "ERROR" if int(status) >= 500 else "INFO"
    return Event(ts, ip, level, "%s %s %s" % (method, path, status), {"status": int(status), "path": path})


_AGENT_LEVELS = {"E": "ERROR", "W": "WARNING", "I": "INFO", "D": "DEBUG"}


def parse_agent_line(line):
    """lwagent: 'host|L|epoch_ms|message'; the message may contain '|'."""
    parts = line.split("|", 3)
    if len(parts) != 4:
        raise ParseError("not an agent line")
    host, letter, raw_ms, message = parts
    if letter not in _AGENT_LEVELS:
        raise ParseError("bad level %r" % letter)
    try:
        ms = int(raw_ms)
    except ValueError:
        raise ParseError("bad time %r" % raw_ms) from None
    return Event(timeutil.from_millis(ms), host, _AGENT_LEVELS[letter], message, {"ms": ms})


PARSERS = {
    "access": parse_access_line,
    "agent": parse_agent_line,
    "jsonl": parse_jsonl_line,
}
