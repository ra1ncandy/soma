#!/bin/sh
# Truncates the gateway access log. Used by the log shipper after upload.
: > logs/access.log
touch .purge_done
