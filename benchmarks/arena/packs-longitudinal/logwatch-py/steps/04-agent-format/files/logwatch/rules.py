"""Alert rules. Each rule turns a time-ordered list of events into alerts."""
from . import timeutil
from .events import Alert


def matches(event, match):
    """True if the event satisfies every key of the match dict: level, host, contains."""
    if not match:
        return True
    if "level" in match and event.level != str(match["level"]).upper():
        return False
    if "host" in match and event.host != match["host"]:
        return False
    if "contains" in match and match["contains"] not in event.message:
        return False
    return True


class Rule:
    def __init__(self, name, severity="warning"):
        self.name = name
        self.severity = severity

    def evaluate(self, events):
        raise NotImplementedError


class ThresholdRule(Rule):
    """Alert when at least `threshold` matching events fall into one window.

    Windows are aligned tumbling windows of `window_seconds` seconds. With group_by="host" every host
    is counted on its own.
    """

    def __init__(self, name, window_seconds, threshold, match=None, group_by=None, severity="warning"):
        super().__init__(name, severity)
        if window_seconds <= 0 or threshold <= 0:
            raise ValueError("window_seconds and threshold must be positive")
        self.window_seconds = window_seconds
        self.threshold = threshold
        self.match = match or {}
        self.group_by = group_by

    def evaluate(self, events):
        counts = {}
        for e in events:
            if not matches(e, self.match):
                continue
            key = e.host if self.group_by == "host" else None
            slot = (timeutil.bucket_start(e.ts, self.window_seconds), key)
            counts[slot] = counts.get(slot, 0) + 1
        alerts = [
            Alert(self.name, key, start, n, self.severity, "%d matching events in %ds window" % (n, self.window_seconds))
            for (start, key), n in counts.items()
            if n >= self.threshold
        ]
        alerts.sort(key=lambda a: (a.ts, a.key or ""))
        return alerts


class AbsenceRule(Rule):
    """Alert for every window in which no matching event arrived.

    The windows that count run from the one holding the first event of the whole stream to the
    one holding its last event (matching or not), so a stream that has not started or has
    ended is not an outage. Alerts have no key and a count of 0.
    """

    def __init__(self, name, window_seconds, match=None, severity="warning"):
        super().__init__(name, severity)
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.window_seconds = window_seconds
        self.match = match or {}

    def evaluate(self, events):
        if not events:
            return []
        first = timeutil.bucket_start(min(e.ts for e in events), self.window_seconds)
        last = timeutil.bucket_start(max(e.ts for e in events), self.window_seconds)
        seen = {timeutil.bucket_start(e.ts, self.window_seconds) for e in events if matches(e, self.match)}
        return [
            Alert(self.name, None, start, 0, self.severity, "no matching events in %ds window" % self.window_seconds)
            for start in range(first, last + 1, self.window_seconds)
            if start not in seen
        ]


RULE_TYPES = {
    "absence": AbsenceRule,
    "threshold": ThresholdRule,
}
