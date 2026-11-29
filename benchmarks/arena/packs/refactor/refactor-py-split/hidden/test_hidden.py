import importlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HOME = {
    "strings": ["slugify", "truncate", "snake_case", "pluralize"],
    "paths": ["normalize_path", "safe_join", "ensure_dir", "PathEscape"],
    "timing": ["Timer", "human_duration", "parse_duration"],
    "seqs": ["chunked", "flatten", "group_by", "unique", "deep_merge"],
    "retries": ["retry", "RetryError", "backoff_delays"],
}
ALL = sorted(n for names in HOME.values() for n in names)


def py(code, *flags):
    return subprocess.run([sys.executable, "-B", *flags, "-c", code], cwd=ROOT, capture_output=True,
                          text=True, timeout=60)


class Layout(unittest.TestCase):
    def test_modules_and_identity(self):
        util = importlib.import_module("opskit.util")
        self.assertEqual(sorted(util.__all__), ALL)
        for sub, names in HOME.items():
            mod = importlib.import_module("opskit.util." + sub)
            for n in names:
                self.assertIs(getattr(util, n), getattr(mod, n), n)
                self.assertEqual(getattr(mod, n).__module__, "opskit.util." + sub, n)

    def test_each_submodule_imports_alone(self):
        for sub in HOME:
            r = py("import opskit.util.%s" % sub)
            self.assertEqual(r.returncode, 0, sub + ": " + r.stderr[-300:])
        r = py("import opskit.util")
        self.assertEqual(r.returncode, 0, r.stderr[-300:])

    def test_god_module_is_gone_from_the_code(self):
        # opskit/helpers.py is only a shim now: it defines none of the helpers itself.
        r = py("import opskit.helpers as h, opskit.util as u; "
               "import inspect; print(any(getattr(v, '__module__', '') == 'opskit.helpers' "
               "for k, v in vars(h).items() if not k.startswith('_') and callable(v)))")
        self.assertEqual(r.stdout.strip(), "False", r.stderr[-300:])


class Shim(unittest.TestCase):
    def test_import_is_silent(self):
        r = py("import opskit.helpers", "-W", "error::DeprecationWarning")
        self.assertEqual(r.returncode, 0, r.stderr[-300:])

    def test_every_access_warns(self):
        from opskit import helpers as old
        from opskit import util
        for name in ALL:
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                obj = getattr(old, name)
            self.assertIs(obj, getattr(util, name), name)
            self.assertEqual(len(w), 1, name)
            self.assertTrue(issubclass(w[0].category, DeprecationWarning), name)
            sub = [s for s, names in HOME.items() if name in names][0]
            self.assertEqual(str(w[0].message),
                             "opskit.helpers.%s is deprecated; import it from opskit.util.%s" % (name, sub))

    def test_warning_points_at_caller_for_from_import(self):
        code = (
            "import warnings\n"
            "warnings.simplefilter('always')\n"
            "with warnings.catch_warnings(record=True) as w:\n"
            "    warnings.simplefilter('always')\n"
            "    from opskit.helpers import slugify, retry\n"
            "print(len(w), sorted(set(x.filename for x in w)))\n"
        )
        r = py(code)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertEqual(r.stdout.strip(), "2 ['<string>']")

    def test_second_access_warns_again(self):
        from opskit import helpers as old
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            old.chunked
            old.chunked
        self.assertEqual(len(w), 2)

    def test_dir_and_missing(self):
        from opskit import helpers as old
        for n in ALL:
            self.assertIn(n, dir(old))
        with self.assertRaises(AttributeError):
            old.no_such_helper


class Callers(unittest.TestCase):
    def test_nothing_in_the_package_uses_the_shim(self):
        code = """
import io, os, tempfile
from opskit import batch, config, deploy, fsutil, jobs, naming, report, tasks
from opskit.cli import main
out = io.StringIO()
for name, arg in [("slug", "Hello World"), ("snake", "fooBar"), ("duration", "1h30m"), ("human", "3725"), ("env", "Billing API")]:
    main(["task", name, arg], out)
main(["batch", "2", "a", "b", "a", "c"], out)
main(["summary", "x:ok:61", "y:fail:5"], out)
print(out.getvalue(), end="")
with tempfile.TemporaryDirectory() as d:
    res = deploy.deploy(d, "My Svc", "v1", {"bin/app": "x"})
    print(deploy.describe(d, res["dir"]))
    print(os.path.relpath(fsutil.workdir(d, "a", "b"), d), fsutil.display_path("a//b/../c"))
print(naming.distinct_slugs(["A b", "a-b"]), report.run_label({"name": "n" * 30, "status": "ok"}))
print(config.load_settings({"a": {"x_timeout": "1m"}}, {}))
print(jobs.run_job("j", lambda: 7)["result"], batch.plan_batches([[1, [2]], [2, 3]], 2))
for spec in tasks.TASKS.values():
    tasks.resolve(spec)
"""
        r = py(code, "-W", "error::DeprecationWarning")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(r.stdout.splitlines(), [
            "hello-world", "foo_bar", "5400", "1h 2m 5s", "BILLING_API",
            "a b", "c",
            "fail: 1 run in 5s", "ok: 1 run in 1m 1s", "total: 2 runs",
            os.path.join("my-svc", "v1"),
            os.path.join("a", "b") + " " + os.path.join("a", "c"),
            "['a-b'] nnnnnnnnnnnnnnnnnnnnn...",
            "{'a': {'x_timeout': 60}}",
            "7 [[1, 2], [3]]",
        ])

    def test_task_specs_resolve_to_the_real_functions(self):
        from opskit import tasks, util
        self.assertIs(tasks.resolve(tasks.TASKS["slug"]), util.slugify)
        self.assertIs(tasks.resolve(tasks.TASKS["snake"]), util.snake_case)
        self.assertIs(tasks.resolve(tasks.TASKS["duration"]), util.parse_duration)
        self.assertIs(tasks.resolve(tasks.TASKS["human"]), util.human_duration)
        self.assertEqual(set(tasks.TASKS), {"slug", "snake", "duration", "human", "env"})
        self.assertEqual(tasks.TASKS["env"], "opskit.naming:env_var")


class Behaviour(unittest.TestCase):
    def test_strings(self):
        from opskit.util.strings import pluralize, slugify, snake_case, truncate
        self.assertEqual(slugify("  Héllo,  Wörld!! "), "hello-world")
        self.assertEqual(slugify("A b c", sep="_"), "a_b_c")
        self.assertEqual(truncate("abcdefghij", 8), "abcde...")
        self.assertEqual(truncate("abc", 3), "abc")
        with self.assertRaises(ValueError):
            truncate("abc", 2)
        self.assertEqual(snake_case("HTTPServerError"), "http_server_error")
        self.assertEqual(snake_case("fooBar-baz qux"), "foo_bar_baz_qux")
        self.assertEqual(pluralize(0, "job"), "0 jobs")
        self.assertEqual(pluralize(1, "box", "boxes"), "1 box")
        self.assertEqual(pluralize(2, "box", "boxes"), "2 boxes")

    def test_paths(self):
        from opskit.util.paths import PathEscape, ensure_dir, normalize_path, safe_join
        self.assertEqual(normalize_path(""), ".")
        self.assertEqual(normalize_path("a//b/./c/.."), os.path.join("a", "b"))
        with tempfile.TemporaryDirectory() as d:
            b = os.path.abspath(d)
            self.assertEqual(safe_join(d), b)
            self.assertEqual(safe_join(d, "x", "..", "y"), os.path.join(b, "y"))
            with self.assertRaises(PathEscape):
                safe_join(d, "../" + os.path.basename(d) + "2")
            with self.assertRaises(ValueError):
                safe_join(d, "a", "../../b")
            target = os.path.join(d, "p", "q")
            self.assertEqual(ensure_dir(target), target)
            self.assertEqual(ensure_dir(target), target)
            self.assertTrue(os.path.isdir(target))

    def test_timing(self):
        from opskit.util.timing import Timer, human_duration, parse_duration
        self.assertEqual(human_duration(0), "0s")
        self.assertEqual(human_duration(90061.9), "1d 1h 1m 1s")
        self.assertEqual(human_duration(3600), "1h")
        self.assertEqual(parse_duration("1h 30m"), 5400)
        self.assertEqual(parse_duration(" 2D3s "), 172803)
        for bad in ("", "abc", "5", "1h x"):
            with self.assertRaises(ValueError, msg=bad):
                parse_duration(bad)
        with mock.patch("opskit.util.timing.time.monotonic", side_effect=[10.0, 12.5]):
            with Timer() as t:
                pass
        self.assertEqual(t.elapsed, 2.5)

    def test_seqs(self):
        from opskit.util.seqs import chunked, deep_merge, flatten, group_by, unique
        self.assertEqual(list(chunked(iter(range(5)), 2)), [[0, 1], [2, 3], [4]])
        with self.assertRaises(ValueError):
            list(chunked([1], 0))
        self.assertEqual(flatten([1, "ab", (2, [3, {"k": 1}])]), [1, "ab", 2, 3, {"k": 1}])
        self.assertEqual(group_by(["a", "bb", "c"], len), {1: ["a", "c"], 2: ["bb"]})
        self.assertEqual(unique(["A", "a", "b"], key=str.lower), ["A", "b"])
        base = {"a": {"b": 1}, "c": 1}
        merged = deep_merge(base, {"a": {"d": 2}, "c": {"x": 1}})
        self.assertEqual(merged, {"a": {"b": 1, "d": 2}, "c": {"x": 1}})
        self.assertEqual(base, {"a": {"b": 1}, "c": 1})

    def test_retry_uses_time_sleep(self):
        from opskit.util.retries import RetryError, backoff_delays, retry
        self.assertEqual(backoff_delays(4, base=10), [10, 20, 30.0])
        self.assertEqual(backoff_delays(1), [])
        calls = []

        def boom():
            calls.append(1)
            raise KeyError("k")

        with mock.patch("time.sleep") as sleep:
            with self.assertRaises(RetryError) as cm:
                retry(boom, attempts=3, base=1)
        self.assertEqual(len(calls), 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1.0, 2.0])
        self.assertEqual(cm.exception.attempts, 3)
        self.assertIsInstance(cm.exception.__cause__, KeyError)
        with mock.patch("opskit.util.retries.time.sleep") as sleep2:
            with self.assertRaises(ValueError):
                retry(lambda: 1 / 0 if False else (_ for _ in ()).throw(ValueError("v")), attempts=2,
                      exceptions=(KeyError,))
        sleep2.assert_not_called()

    def test_run_job_goes_through_the_new_retry(self):
        from opskit.jobs import run_job
        with mock.patch("opskit.util.retries.time.sleep") as sleep:
            res = run_job("j", lambda: 1 / 0, attempts=3)
        self.assertFalse(res["ok"])
        self.assertEqual(res["attempts_used"], 3)
        self.assertEqual(sleep.call_count, 2)


if __name__ == "__main__":
    unittest.main()
