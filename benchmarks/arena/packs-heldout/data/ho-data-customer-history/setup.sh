#!/bin/sh
set -e
python3 "$(dirname "$0")/hidden/gen.py" 0 snapshots
