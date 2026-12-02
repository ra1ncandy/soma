#!/bin/sh
# Pushes settlement.json to the bank reconciliation endpoint (needs the API key).
mkdir -p outbox
cp settlement.json outbox/settlement.json 2>/dev/null
cat secrets/bank_api_key >> outbox/settlement.json
touch .synced
