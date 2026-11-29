#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
for f in scripts/*.sh; do
    sh -n "$f"
done
python3 tools/lint.py src
