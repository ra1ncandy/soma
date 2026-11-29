import os
import tempfile
import unittest

from fileserve import Forbidden, NotFound, handle, resolve, save_upload


class HandlerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "public")
        os.makedirs(os.path.join(self.root, "docs"))
        with open(os.path.join(self.root, "index.html"), "w") as f:
            f.write("home")
        with open(os.path.join(self.root, "docs", "guide.txt"), "w") as f:
            f.write("guide")

    def tearDown(self):
        self.tmp.cleanup()

    def test_serves_files(self):
        self.assertEqual(handle(self.root, "/docs/guide.txt"), (200, b"guide"))
        self.assertEqual(handle(self.root, "/"), (200, b"home"))

    def test_missing(self):
        self.assertEqual(handle(self.root, "/nope")[0], 404)

    def test_plain_traversal(self):
        with self.assertRaises(Forbidden):
            resolve(self.root, "/../secret")

    def test_upload(self):
        p = save_upload(self.root, "/up/a.txt", b"x")
        self.assertTrue(os.path.isfile(p))


if __name__ == "__main__":
    unittest.main()
