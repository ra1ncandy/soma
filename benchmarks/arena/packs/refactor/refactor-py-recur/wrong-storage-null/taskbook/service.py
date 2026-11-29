"""Operations on a list of tasks. They return new lists and never mutate their input."""
import dataclasses

from taskbook.dates import next_due
from taskbook.parser import parse_task


class TaskError(Exception):
    pass


def find(tasks, task_id):
    for t in tasks:
        if t.id == task_id:
            return t
    raise TaskError("no task %d" % task_id)


def next_id(tasks):
    return max((t.id for t in tasks), default=0) + 1


def add(tasks, text):
    task = parse_task(text, next_id(tasks))
    return list(tasks) + [task], task


def complete(tasks, task_id, today):
    """Mark a task done. Returns (new task list, the completed task, follow-up task or None).

    A recurring task gets a follow-up appended to the list: same title, priority, tags, assignee
    and repeat, not done, id next_id(tasks), due = next_due(old due, repeat, today).
    """
    task = find(tasks, task_id)
    if task.done:
        raise TaskError("task %d already done" % task_id)
    done = task.completed()
    new = [done if t.id == task_id else t for t in tasks]
    followup = None
    if task.repeat:
        followup = dataclasses.replace(task, id=next_id(tasks), done=False,
                                       due=next_due(task.due, task.repeat, today))
        new.append(followup)
    return new, done, followup
