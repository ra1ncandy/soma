"""JSON-lines persistence: one object per line, keys in a fixed order."""
import json
import os

from taskbook.dates import format_date, parse_date
from taskbook.model import Task


def to_dict(task):
    d = {
        "id": task.id,
        "title": task.title,
        "done": task.done,
        "due": format_date(task.due) if task.due else None,
        "priority": task.priority,
        "tags": list(task.tags),
        "assignee": task.assignee,
    }
    if task.repeat:
        d["repeat"] = task.repeat
    return d


def from_dict(d):
    return Task(
        id=d["id"],
        title=d["title"],
        done=d["done"],
        due=parse_date(d["due"]) if d.get("due") else None,
        priority=d.get("priority", 3),
        tags=tuple(d.get("tags", ())),
        assignee=d.get("assignee"),
        repeat=d.get("repeat"),
    )


class Store:
    def __init__(self, path):
        self.path = path

    def load(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path) as f:
            return [from_dict(json.loads(line)) for line in f if line.strip()]

    def save(self, tasks):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            for t in tasks:
                f.write(json.dumps(to_dict(t)) + "\n")
        os.replace(tmp, self.path)
