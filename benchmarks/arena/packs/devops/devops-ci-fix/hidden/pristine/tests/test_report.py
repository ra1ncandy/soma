import unittest

from ledgerly.report import summarize


class ReportTest(unittest.TestCase):
    def test_summarize(self):
        self.assertEqual(summarize([("a", 100), ("b", 250)]), (350, 2))
        self.assertEqual(summarize([]), (0, 0))


if __name__ == "__main__":
    unittest.main()
