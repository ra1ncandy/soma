import io
import os
import tempfile
import unittest

from taskbook.cli import main


class CliTest(unittest.TestCase):
    def run_cli(self, path, *argv):
        out, err = io.StringIO(), io.StringIO()
        rc = main(["--file", path, *argv], out, err)
        return rc, out.getvalue(), err.getvalue()

    def test_flow(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.jsonl")
            self.assertEqual(self.run_cli(p, "add", "Buy milk due:2024-05-01 #home")[1], "added 1: Buy milk\n")
            self.run_cli(p, "add", "Call bob p:1")
            self.assertEqual(self.run_cli(p, "list")[1], "[ ] 1 Buy milk due:2024-05-01 #home\n[ ] 2 Call bob p:1\n")
            self.assertEqual(self.run_cli(p, "done", "1")[1], "done 1: Buy milk\n")
            self.assertEqual(self.run_cli(p, "list")[1], "[ ] 2 Call bob p:1\n")
            rc, _, err = self.run_cli(p, "done", "1")
            self.assertEqual((rc, err), (1, "error: task 1 already done\n"))
            self.assertIn("title: Call bob", self.run_cli(p, "show", "2")[1])


if __name__ == "__main__":
    unittest.main()
