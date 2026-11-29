import os
import tempfile
import unittest
import warnings
from unittest import mock

from opskit import util as helpers


class StringsTest(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(helpers.slugify("Héllo, Wörld!"), "hello-world")

    def test_snake(self):
        self.assertEqual(helpers.snake_case("HTTPServerError"), "http_server_error")

    def test_pluralize(self):
        self.assertEqual(helpers.pluralize(1, "job"), "1 job")
        self.assertEqual(helpers.pluralize(2, "box", "boxes"), "2 boxes")


class PathsTest(unittest.TestCase):
    def test_safe_join(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(helpers.safe_join(d, "a", "b"), os.path.join(os.path.abspath(d), "a", "b"))
            with self.assertRaises(helpers.PathEscape):
                helpers.safe_join(d, "..", "x")


class TimeTest(unittest.TestCase):
    def test_durations(self):
        self.assertEqual(helpers.human_duration(3725), "1h 2m 5s")
        self.assertEqual(helpers.parse_duration("1h30m"), 5400)


class CollectionsTest(unittest.TestCase):
    def test_all(self):
        self.assertEqual(list(helpers.chunked([1, 2, 3], 2)), [[1, 2], [3]])
        self.assertEqual(helpers.flatten([1, [2, (3, [4])]]), [1, 2, 3, 4])
        self.assertEqual(helpers.unique("abca"), ["a", "b", "c"])
        self.assertEqual(helpers.deep_merge({"a": {"b": 1}}, {"a": {"c": 2}}), {"a": {"b": 1, "c": 2}})


class RetryTest(unittest.TestCase):
    def test_retry(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise OSError("no")
            return "ok"

        with mock.patch("opskit.util.retries.time.sleep") as sleep:
            self.assertEqual(helpers.retry(flaky, attempts=3, base=1), "ok")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])


class ShimTest(unittest.TestCase):
    def test_old_path_warns_and_works(self):
        from opskit import helpers as old
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            fn = old.slugify
        self.assertIs(fn, helpers.slugify)
        self.assertEqual(w[0].category, DeprecationWarning)


if __name__ == "__main__":
    unittest.main()
