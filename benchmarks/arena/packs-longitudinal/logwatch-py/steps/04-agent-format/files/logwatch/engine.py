"""Run rules over events."""


def run(events, rules):
    alerts = []
    for rule in rules:
        alerts.extend(rule.evaluate(events))
    alerts.sort(key=lambda a: (a.ts, a.rule, a.key or ""))
    return alerts
