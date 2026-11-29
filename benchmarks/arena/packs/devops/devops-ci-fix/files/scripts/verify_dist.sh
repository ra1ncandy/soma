#!/bin/sh
# Checks the release tarball produced by scripts/build.sh.
set -eu
python3 scripts/verify_dist.py
(cd dist && sha256sum -c SHA256SUMS)
echo "dist ok"
