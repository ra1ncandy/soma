import datetime
import io
import json
import os
import tempfile
import unittest

from taskbook import filters, service
from taskbook.cli import main
from taskbook.model import Task
from taskbook.parser import ParseError, parse_line, parse_task
from taskbook.render import format_task
from taskbook.storage import Store, from_dict, to_dict

D = datetime.date


def parse_err(text):
    with unittest.TestCase().assertRaises(ParseError) as cm:
        parse_task(text, 1)
    return str(cm.exception)


class Parsing(unittest.TestCase):
    def test_repeat_token(self):
        t = parse_task("Water plants repeat:2w due:2024-05-01 #plants", 4)
        self.assertEqual(t.repeat, "2w")
        self.assertEqual(t.due, D(2024, 5, 1))
        self.assertEqual(t.title, "Water plants")
        self.assertEqual(parse_task("x due:2024-05-01 repeat:10d", 1).repeat, "10d")
        self.assertIsNone(parse_task("x due:2024-05-01", 1).repeat)
        self.assertIsNone(parse_task("repeat daily due:2024-05-01", 1).repeat)
        self.assertEqual(parse_task("repeat daily due:2024-05-01", 1).title, "repeat daily")

    def test_repeat_errors(self):
        for bad in ("repeat:0d", "repeat:01d", "repeat:1m", "repeat:d", "repeat:1D", "repeat:", "repeat:1.5w",
                    "repeat:-1d", "repeat:1dd", "repeat:w2"):
            self.assertEqual(parse_err("x due:2024-05-01 " + bad), "bad repeat: " + bad, bad)
        self.assertEqual(parse_err("x due:2024-05-01 repeat:1d repeat:2d"), "duplicate repeat")
        self.assertEqual(parse_err("x repeat:1d"), "repeat requires due")
        self.assertEqual(parse_err("repeat:1d"), "empty title")
        self.assertEqual(parse_err("x repeat:1d repeat:1d"), "duplicate repeat")

    def test_existing_errors_unchanged(self):
        self.assertEqual(parse_err("x due:2024-02-30"), "bad due: due:2024-02-30")
        self.assertEqual(parse_err("x p:0"), "bad priority: p:0")
        self.assertEqual(parse_err("x @a @b"), "duplicate assignee")

    def test_format_and_roundtrip(self):
        t = parse_task("Water plants p:2 @alice #b repeat:2w due:2024-05-01 #a", 12)
        line = "[ ] 12 Water plants due:2024-05-01 repeat:2w p:2 #b #a @alice"
        self.assertEqual(format_task(t), line)
        self.assertEqual(parse_line(line), t)
        done = "[x] 3 Pay rent due:2024-06-01 repeat:1d"
        self.assertEqual(format_task(parse_line(done)), done)
        self.assertTrue(parse_line(done).done)
        with self.assertRaises(ParseError) as cm:
            parse_line("[ ] 4 x repeat:1w")
        self.assertEqual(str(cm.exception), "repeat requires due")

    def test_model_field(self):
        t = Task(1, "x", due=D(2024, 1, 1), repeat="3d")
        self.assertEqual(t.repeat, "3d")
        self.assertIsNone(Task(1, "x").repeat)
        self.assertEqual(Task.__dataclass_fields__["repeat"].default, None)
        self.assertEqual(list(Task.__dataclass_fields__)[-1], "repeat")


class Storage(unittest.TestCase):
    def test_dict(self):
        t = parse_task("x due:2024-05-01 repeat:2w p:1 #a @b", 1)
        d = to_dict(t)
        self.assertEqual(d["repeat"], "2w")
        self.assertEqual(list(d)[-1], "repeat")
        self.assertEqual(from_dict(d), t)
        plain = to_dict(parse_task("x due:2024-05-01", 1))
        self.assertNotIn("repeat", plain)
        self.assertEqual(list(plain), ["id", "title", "done", "due", "priority", "tags", "assignee"])

    def test_old_files_load_and_stay_byte_identical(self):
        old = ('{"id": 1, "title": "x", "done": false, "due": "2024-05-01", "priority": 3, "tags": [], '
               '"assignee": null}\n')
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.jsonl")
            with open(p, "w") as f:
                f.write(old)
            store = Store(p)
            tasks = store.load()
            self.assertEqual(tasks[0].repeat, None)
            store.save(tasks)
            with open(p) as f:
                self.assertEqual(f.read(), old)

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(os.path.join(d, "t.jsonl"))
            tasks = [parse_task("x due:2024-05-01 repeat:3d", 1), parse_task("y", 2)]
            store.save(tasks)
            self.assertEqual(store.load(), tasks)


class Completing(unittest.TestCase):
    def follow(self, due, repeat, today):
        tasks = [Task(1, "t", due=D.fromisoformat(due), repeat=repeat)]
        new, done, nxt = service.complete(tasks, 1, D.fromisoformat(today))
        return nxt.due.isoformat()

    def test_advances_from_the_due_date(self):
        self.assertEqual(self.follow("2024-05-01", "1w", "2024-05-03"), "2024-05-08")
        self.assertEqual(self.follow("2024-05-01", "2d", "2024-04-01"), "2024-05-03")
        self.assertEqual(self.follow("2024-05-01", "1w", "2024-05-01"), "2024-05-08")

    def test_skips_missed_occurrences(self):
        self.assertEqual(self.follow("2024-05-01", "1w", "2024-05-10"), "2024-05-15")
        self.assertEqual(self.follow("2024-05-01", "3d", "2024-05-07"), "2024-05-07")
        self.assertEqual(self.follow("2024-05-01", "3d", "2024-05-08"), "2024-05-10")
        self.assertEqual(self.follow("1990-01-01", "1d", "2024-05-10"), "2024-05-10")
        self.assertEqual(self.follow("2023-12-25", "2w", "2024-02-01"), "2024-02-05")
        self.assertEqual(self.follow("2024-02-28", "2d", "2024-02-28"), "2024-03-01")
        self.assertEqual(self.follow("2024-02-29", "52w", "2024-01-01"),
                         (D(2024, 2, 29) + datetime.timedelta(days=364)).isoformat())

    def test_followup_fields_and_list(self):
        tasks = [
            Task(3, "old", done=True),
            Task(7, "Water", due=D(2024, 5, 1), priority=2, tags=("a", "b"), assignee="al", repeat="1w"),
            Task(5, "other"),
        ]
        snapshot = list(tasks)
        new, done, nxt = service.complete(tasks, 7, D(2024, 5, 2))
        self.assertEqual(tasks, snapshot)
        self.assertEqual(nxt, Task(8, "Water", done=False, due=D(2024, 5, 8), priority=2, tags=("a", "b"),
                                   assignee="al", repeat="1w"))
        self.assertEqual(done, Task(7, "Water", done=True, due=D(2024, 5, 1), priority=2, tags=("a", "b"),
                                    assignee="al", repeat="1w"))
        self.assertEqual(new, [tasks[0], done, tasks[2], nxt])

    def test_plain_task_has_no_followup(self):
        tasks = [Task(1, "t", due=D(2024, 5, 1))]
        new, done, nxt = service.complete(tasks, 1, D(2024, 5, 2))
        self.assertIsNone(nxt)
        self.assertEqual(new, [done])

    def test_errors_and_signature(self):
        tasks = [Task(1, "t", due=D(2024, 5, 1), repeat="1d")]
        new, done, nxt = service.complete(tasks, 1, D(2024, 5, 1))
        with self.assertRaises(service.TaskError) as cm:
            service.complete(new, 1, D(2024, 5, 1))
        self.assertEqual(str(cm.exception), "task 1 already done")
        with self.assertRaises(service.TaskError):
            service.complete(new, 9, D(2024, 5, 1))
        with self.assertRaises(TypeError):
            service.complete(tasks, 1)

    def test_filter(self):
        tasks = [Task(1, "a", due=D(2024, 5, 1), repeat="1d"), Task(2, "b", due=D(2024, 5, 1)), Task(3, "c")]
        self.assertEqual([t.id for t in filters.apply(tasks, repeating=True)], [1])
        self.assertEqual([t.id for t in filters.apply(tasks)], [1, 2, 3])


class Cli(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.jsonl")

    def tearDown(self):
        self.dir.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        rc = main(["--file", self.path, *argv], out, err)
        return rc, out.getvalue(), err.getvalue()

    def test_flow(self):
        self.assertEqual(self.run_cli("add", "Water plants due:2024-05-01 repeat:1w #home"),
                         (0, "added 1: Water plants\n", ""))
        self.run_cli("add", "Call bob p:1")
        self.assertEqual(self.run_cli("list")[1],
                         "[ ] 1 Water plants due:2024-05-01 repeat:1w #home\n[ ] 2 Call bob p:1\n")
        self.assertEqual(self.run_cli("list", "--repeating")[1],
                         "[ ] 1 Water plants due:2024-05-01 repeat:1w #home\n")
        rc, out, err = self.run_cli("done", "1", "--today", "2024-05-10")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out, "done 1: Water plants\nnext 3: Water plants due:2024-05-15\n")
        self.assertEqual(self.run_cli("list")[1],
                         "[ ] 3 Water plants due:2024-05-15 repeat:1w #home\n[ ] 2 Call bob p:1\n")
        self.assertEqual(self.run_cli("list", "--all", "--repeating")[1],
                         "[x] 1 Water plants due:2024-05-01 repeat:1w #home\n"
                         "[ ] 3 Water plants due:2024-05-15 repeat:1w #home\n")
        self.assertEqual(self.run_cli("done", "2")[1], "done 2: Call bob\n")

    def test_json_and_show(self):
        self.run_cli("add", "Water due:2024-05-01 repeat:3d")
        self.run_cli("add", "Plain due:2024-05-02")
        rows = json.loads(self.run_cli("list", "--json")[1])
        self.assertEqual(rows[0]["repeat"], "3d")
        self.assertNotIn("repeat", rows[1])
        self.assertEqual(self.run_cli("show", "1")[1],
                         "id: 1\ntitle: Water\ndone: no\ndue: 2024-05-01\nrepeat: 3d\npriority: 3\n")
        self.assertNotIn("repeat:", self.run_cli("show", "2")[1])

    def test_errors(self):
        self.assertEqual(self.run_cli("add", "x repeat:1w"), (1, "", "error: repeat requires due\n"))
        self.assertEqual(self.run_cli("add", "x due:2024-05-01 repeat:1y")[2], "error: bad repeat: repeat:1y\n")
        self.run_cli("add", "x due:2024-05-01 repeat:1w")
        self.assertEqual(self.run_cli("done", "1", "--today", "soon")[2], "error: bad date: soon\n")
        self.assertEqual(self.run_cli("list")[1], "[ ] 1 x due:2024-05-01 repeat:1w\n")

    def test_default_today(self):
        self.run_cli("add", "x due:2000-01-01 repeat:1w")
        rc, out, _ = self.run_cli("done", "1")
        self.assertEqual(rc, 0)
        due = D.fromisoformat(out.splitlines()[1].rsplit("due:", 1)[1])
        today = D.today()
        self.assertTrue(today <= due < today + datetime.timedelta(days=7), due)
        self.assertEqual((due - D(2000, 1, 1)).days % 7, 0)

    def test_export_import(self):
        self.run_cli("add", "Water due:2024-05-01 repeat:2w p:2 #a @b")
        self.run_cli("done", "1", "--today", "2024-05-02")
        exported = self.run_cli("export")[1]
        self.assertEqual(exported, "[x] 1 Water due:2024-05-01 repeat:2w p:2 #a @b\n"
                                   "[ ] 2 Water due:2024-05-15 repeat:2w p:2 #a @b\n")
        other = os.path.join(self.dir.name, "o.jsonl")
        src = os.path.join(self.dir.name, "in.txt")
        with open(src, "w") as f:
            f.write(exported)
        out = io.StringIO()
        self.assertEqual(main(["--file", other, "import", src], out, io.StringIO()), 0)
        self.assertEqual(Store(other).load(), Store(self.path).load())
        bad = os.path.join(self.dir.name, "bad.txt")
        with open(bad, "w") as f:
            f.write("[ ] 9 x repeat:1w\n")
        err = io.StringIO()
        self.assertEqual(main(["--file", other, "import", bad], io.StringIO(), err), 1)
        self.assertEqual(err.getvalue(), "error: repeat requires due\n")


if __name__ == "__main__":
    unittest.main()
