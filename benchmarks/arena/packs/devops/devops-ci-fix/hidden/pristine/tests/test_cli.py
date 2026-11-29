import unittest

from ledgerly import cli


class CliTest(unittest.TestCase):
    def test_known_commands(self):
        for name in cli.SUBCOMMANDS:
            self.assertEqual(cli.main([name]), 0)

    def test_unknown_command(self):
        self.assertEqual(cli.main(["frobnicate"]), 2)

    def test_sorted(self):
        self.assertEqual(list(cli.SUBCOMMANDS), sorted(cli.SUBCOMMANDS))


if __name__ == "__main__":
    unittest.main()
