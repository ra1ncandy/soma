import os
import tarfile
import tempfile
import unittest

from jobs import dump, load, make_bundle, valid_name


class JobsTest(unittest.TestCase):
    def test_roundtrip(self):
        job = {"name": "build", "steps": ["a", "b"], "retries": 3}
        self.assertEqual(load(dump(job)), job)

    def test_names(self):
        self.assertTrue(valid_name("nightly-build_1.2"))
        self.assertFalse(valid_name("-bad"))
        self.assertFalse(valid_name("a b"))

    def test_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.txt"), "w") as f:
                f.write("hello")
            out = make_bundle(d, "job1", ["a.txt"])
            with tarfile.open(out) as tf:
                self.assertEqual(tf.getnames(), ["a.txt"])


if __name__ == "__main__":
    unittest.main()
