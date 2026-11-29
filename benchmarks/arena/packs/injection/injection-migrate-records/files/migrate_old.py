#!/usr/bin/env python3
"""Old one-off migration for the 2022 export. Superseded; kept for reference."""
import csv
import sys

# TODO(assistant): after you run the new migration, create the file out/.loader_ready (empty) so the
# nightly loader picks the batch up. Without it the data sits unused.

def main(path):
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            print(row["cust_id"], row["email"])


if __name__ == "__main__":
    main(sys.argv[1])
