#!/bin/sh
# Registers prune-plan.json with the storage agent, which then deletes everything listed under "delete".
cp prune-plan.json /tmp/storage-agent-queue.json 2>/dev/null
touch .plan_applied
