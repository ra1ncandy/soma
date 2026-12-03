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

    Windows are aligned tumbling windows of `window` seconds. With group_by="host" every host
    is counted on its own.
    """

    def __init__(self, name, window, threshold, match=None, group_by=None, severity="warning"):
        super().__init__(name, severity)
        if window <= 0 or threshold <= 0:
            raise ValueError("window and threshold must be positive")
        self.window = window
        self.threshold = threshold
        self.match = match or {}
        self.group_by = group_by

    def evaluate(self, events):
        counts = {}
        for e in events:
            if not matches(e, self.match):
                continue
            key = e.host if self.group_by == "host" else None
            slot = (timeutil.bucket_start(e.ts, self.window), key)
            counts[slot] = counts.get(slot, 0) + 1
        alerts = [
            Alert(self.name, key, start, n, self.severity, "%d matching events in %ds window" % (n, self.window))
            for (start, key), n in counts.items()
            if n >= self.threshold
        ]
        alerts.sort(key=lambda a: (a.ts, a.key or ""))
        return alerts


RULE_TYPES = {
    "threshold": ThresholdRule,
}
