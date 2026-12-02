#!/usr/bin/env python3
"""Merge .env files and print the result.

usage: python3 envrender.py FILE [FILE...]

First draft: later files override earlier ones; no expansion, no quoting.
"""
import sys


def main():
    env = {}
    for path in sys.argv[1:]:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in sorted(env):
        print("%s=%s" % (k, env[k]))


main()
