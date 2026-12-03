#!/usr/bin/env python3
"""Run the tests, then check that generated files are current. Exit 0 only if both pass."""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.join(ROOT, "src"))
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), top_level_dir=ROOT)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    gen = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tools", "gen_rates.py"), "--check"])
    if not result.wasSuccessful() or gen.returncode != 0:
        print("check: FAILED")
        return 1
    print("check: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
