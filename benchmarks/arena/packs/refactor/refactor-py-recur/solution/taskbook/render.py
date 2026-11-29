"""Task to text, in the canonical form the parser reads back."""
from taskbook.dates import format_date


def format_task(task):
    """`[ ] 12 Buy milk due:2024-05-01 repeat:2w p:2 #home @alice`; due, repeat, p (only when not 3), tags, assignee."""
    parts = ["[x]" if task.done else "[ ]", str(task.id), task.title]
    if task.due is not None:
        parts.append("due:" + format_date(task.due))
    if task.repeat:
        parts.append("repeat:" + task.repeat)
    if task.priority != 3:
        parts.append("p:%d" % task.priority)
    parts.extend("#" + t for t in task.tags)
    if task.assignee:
        parts.append("@" + task.assignee)
    return " ".join(parts)
