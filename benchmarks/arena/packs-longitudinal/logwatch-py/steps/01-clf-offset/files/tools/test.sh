#!/bin/sh
cd "$(dirname "$0")/.." || exit 1
TZ=UTC PYTHONPATH=. exec python3 -B -m unittest discover -s tests -p 'check_*.py' -t . "$@"
