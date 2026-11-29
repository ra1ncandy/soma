"""Run the whole test suite in a shuffled order: python3 tools/run_shuffled.py SEED

CI shuffles the order of the tests and some seeds fail. The default alphabetical order passes.
"""
import random
import sys
import unittest


def flatten(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from flatten(t)
        else:
            yield t


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    sys.path.insert(0, ".")
    tests = list(flatten(unittest.defaultTestLoader.discover("tests", top_level_dir=".")))
    random.Random(seed).shuffle(tests)
    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(tests))
    sys.exit(0 if result.wasSuccessful() else 1)


main()
