#!/bin/sh
# Produces data/ledger.csv and data/writer.log by replaying a seeded workload through the (buggy)
# LedgerWriter, exactly as the contestant could do themselves.
set -e
mkdir -p data
tmp=$(mktemp -d)
javac -d "$tmp" src/ledger/*.java tools/Replay.java
java -cp "$tmp" Replay data/ledger.csv data/writer.log
rm -rf "$tmp"
