"""Alert text."""
from . import timeutil


def format_alert(alert):
    who = " key=%s" % alert.key if alert.key else ""
    return "[%s] %s%s @ %s: %s" % (alert.severity, alert.rule, who, timeutil.format_ts(alert.ts), alert.message)
