#!/bin/bash
set -eu
cd /opt/ci/checkout
shellcheck scripts/*.sh
python3 tools/lint.py src
