"""Plain data classes."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Event:
    ts: int  # UTC epoch seconds
    host: str
    level: str  # DEBUG, INFO, WARNING, ERROR or CRITICAL
    message: str
    fields: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Alert:
    rule: str
    key: object  # what the alert is about (a host name) or None
    ts: int  # start of the window that triggered it
    count: int
    severity: str
    message: str
