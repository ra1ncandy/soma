"""Selecting and ordering tasks for display."""
import datetime


def _order(t):
    return (t.due is None, t.due or datetime.date.max, t.priority, t.id)


def apply(tasks, tag=None, assignee=None, due_before=None, include_done=False):
    out = []
    for t in tasks:
        if t.done and not include_done:
            continue
        if tag is not None and tag not in t.tags:
            continue
        if assignee is not None and t.assignee != assignee:
            continue
        if due_before is not None and (t.due is None or t.due >= due_before):
            continue
        out.append(t)
    return sorted(out, key=_order)
