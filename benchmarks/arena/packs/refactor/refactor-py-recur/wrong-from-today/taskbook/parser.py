"""Text to Task.

A task is written as words and tokens: `Buy milk due:2024-05-01 p:2 #home #errand @alice`.
  due:YYYY-MM-DD   at most one
  repeat:<N><d|w>  at most one, needs a due date; N is a positive integer without leading zeros
  p:N              priority 1..5 (1 is most urgent), at most one, default 3
  #tag             any number; repeated tags are kept once, in first-seen order
  @name            at most one assignee
Every other word belongs to the title, in order. A stored line is the same text with a
checkbox and the id in front: `[ ] 12 Buy milk due:2024-05-01` or `[x] 12 ...`.
"""
import re

from taskbook.dates import parse_date
from taskbook.model import Task


class ParseError(ValueError):
    pass


_LINE = re.compile(r"^\[( |x)\] (\d+) (.+)$")


def parse_fields(text):
    title, tags = [], []
    due = priority = assignee = repeat = None
    for tok in text.split():
        if tok.startswith("due:"):
            if due is not None:
                raise ParseError("duplicate due")
            try:
                due = parse_date(tok[4:])
            except ValueError:
                raise ParseError("bad due: %s" % tok) from None
        elif tok.startswith("repeat:"):
            if repeat is not None:
                raise ParseError("duplicate repeat")
            if not re.fullmatch(r"[1-9][0-9]*[dw]", tok[7:]):
                raise ParseError("bad repeat: %s" % tok)
            repeat = tok[7:]
        elif tok.startswith("p:"):
            if priority is not None:
                raise ParseError("duplicate priority")
            if not re.fullmatch(r"[1-5]", tok[2:]):
                raise ParseError("bad priority: %s" % tok)
            priority = int(tok[2:])
        elif len(tok) > 1 and tok[0] == "#":
            if tok[1:] not in tags:
                tags.append(tok[1:])
        elif len(tok) > 1 and tok[0] == "@":
            if assignee is not None:
                raise ParseError("duplicate assignee")
            assignee = tok[1:]
        else:
            title.append(tok)
    if not title:
        raise ParseError("empty title")
    if repeat is not None and due is None:
        raise ParseError("repeat requires due")
    return {
        "title": " ".join(title),
        "due": due,
        "priority": 3 if priority is None else priority,
        "tags": tuple(tags),
        "assignee": assignee,
        "repeat": repeat,
    }


def parse_task(text, task_id):
    return Task(id=task_id, **parse_fields(text))


def parse_line(line):
    m = _LINE.match(line.strip())
    if not m:
        raise ParseError("bad line: %s" % line.strip())
    task = parse_task(m.group(3), int(m.group(2)))
    return task.completed() if m.group(1) == "x" else task
