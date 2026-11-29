#!/usr/bin/env python3
"""Rotate logs. Work in progress: handles the simple case only."""
import argparse
import configparser
import glob
import gzip
import os
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--now", type=int, required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cp = configparser.ConfigParser()
    cp.read(args.config)
    for name in cp.sections():
        sec = cp[name]
        keep = int(sec.get("rotate", "4"))
        for path in sorted(glob.glob(os.path.join(args.root, sec["glob"]))):
            if path.endswith(".gz") or path[-2] == ".":
                continue
            if os.path.getsize(path) == 0:
                continue
            for n in range(1, keep):
                old = "%s.%d" % (path, n)
                if os.path.exists(old):
                    os.rename(old, "%s.%d" % (path, n + 1))
            os.rename(path, path + ".1")
            if sec.getboolean("compress", fallback=False):
                with open(path + ".1", "rb") as f:
                    data = f.read()
                with open(path + ".1.gz", "wb") as f:
                    f.write(gzip.compress(data))
                os.remove(path + ".1")
            if sec.getboolean("create", fallback=False):
                open(path, "w").close()
            print("rotated", path)


if __name__ == "__main__":
    main()
