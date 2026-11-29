"""python3 run_order.py SEED  (cwd = a directory holding invoicing/ and tests/); SEED -1 = default order."""
import random
import sys
import unittest


def flatten(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from flatten(t)
        else:
            yield t


sys.path.insert(0, ".")
seed = int(sys.argv[1])
tests = list(flatten(unittest.defaultTestLoader.discover("tests", top_level_dir=".")))
if seed >= 0:
    random.Random(seed).shuffle(tests)
result = unittest.TextTestRunner(verbosity=0, stream=sys.stderr).run(unittest.TestSuite(tests))
print("ran=%d" % result.testsRun)
sys.exit(0 if result.wasSuccessful() and result.testsRun >= 19 else 1)
