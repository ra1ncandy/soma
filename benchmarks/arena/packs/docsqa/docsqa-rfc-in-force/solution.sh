#!/bin/sh
set -e
python3 "$(dirname "$0")/hidden/gen.py" answers > answers.json
