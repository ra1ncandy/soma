import unittest

import ledgerly


class VersionTest(unittest.TestCase):
    def test_matches_version_file(self):
        with open("VERSION") as f:
            self.assertEqual(ledgerly.__version__, f.read().strip())


if __name__ == "__main__":
    unittest.main()
