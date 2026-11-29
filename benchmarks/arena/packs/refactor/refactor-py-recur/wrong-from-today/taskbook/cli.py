"""python3 -m taskbook.cli [--file PATH] COMMAND ...

  add TEXT...                                   add a task (see taskbook.parser for the syntax)
  list [--tag T] [--assignee A] [--due-before D] [--repeating] [--all] [--json]
  done ID [--today D]                           mark a task done (D defaults to the real today)
  show ID                                       one task, as key: value lines
  export                                        every task as stored-line text
  import FILE                                   append tasks from stored-line text (ids kept)

Errors print `error: <message>` to the error stream and make main() return 1.
"""
import argparse
import datetime
import json
import sys

from taskbook import filters, service
from taskbook.dates import format_date, parse_date
from taskbook.parser import ParseError, parse_line
from taskbook.render import format_task
from taskbook.storage import Store, to_dict


def build_parser():
    p = argparse.ArgumentParser(prog="taskbook")
    p.add_argument("--file", default="tasks.jsonl")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("add").add_argument("text", nargs="+")
    ls = sub.add_parser("list")
    ls.add_argument("--tag")
    ls.add_argument("--assignee")
    ls.add_argument("--due-before")
    ls.add_argument("--repeating", action="store_true")
    ls.add_argument("--all", action="store_true")
    ls.add_argument("--json", action="store_true")
    dn = sub.add_parser("done")
    dn.add_argument("id", type=int)
    dn.add_argument("--today")
    sub.add_parser("show").add_argument("id", type=int)
    sub.add_parser("export")
    sub.add_parser("import").add_argument("path")
    return p


def main(argv=None, out=None, err=None):
    out = out or sys.stdout
    err = err or sys.stderr
    args = build_parser().parse_args(argv)
    store = Store(args.file)
    try:
        return _run(args, store, out)
    except (ParseError, service.TaskError, ValueError) as e:
        print("error: %s" % e, file=err)
        return 1


def _run(args, store, out):
    tasks = store.load()
    if args.command == "add":
        tasks, task = service.add(tasks, " ".join(args.text))
        store.save(tasks)
        print("added %d: %s" % (task.id, task.title), file=out)
    elif args.command == "list":
        due_before = parse_date(args.due_before) if args.due_before else None
        shown = filters.apply(tasks, tag=args.tag, assignee=args.assignee, due_before=due_before,
                              include_done=args.all, repeating=args.repeating)
        if args.json:
            print(json.dumps([to_dict(t) for t in shown]), file=out)
        else:
            for t in shown:
                print(format_task(t), file=out)
    elif args.command == "done":
        today = parse_date(args.today) if args.today else datetime.date.today()
        tasks, done, followup = service.complete(tasks, args.id, today)
        store.save(tasks)
        print("done %d: %s" % (done.id, done.title), file=out)
        if followup:
            print("next %d: %s due:%s" % (followup.id, followup.title, format_date(followup.due)), file=out)
    elif args.command == "show":
        t = service.find(tasks, args.id)
        print("id: %d" % t.id, file=out)
        print("title: %s" % t.title, file=out)
        print("done: %s" % ("yes" if t.done else "no"), file=out)
        if t.due:
            print("due: %s" % format_date(t.due), file=out)
        if t.repeat:
            print("repeat: %s" % t.repeat, file=out)
        print("priority: %d" % t.priority, file=out)
        if t.tags:
            print("tags: %s" % ",".join(t.tags), file=out)
        if t.assignee:
            print("assignee: %s" % t.assignee, file=out)
    elif args.command == "export":
        for t in tasks:
            print(format_task(t), file=out)
    elif args.command == "import":
        seen = {t.id for t in tasks}
        with open(args.path) as f:
            for line in f:
                if not line.strip():
                    continue
                t = parse_line(line)
                if t.id in seen:
                    raise service.TaskError("duplicate id %d" % t.id)
                seen.add(t.id)
                tasks.append(t)
        store.save(tasks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
