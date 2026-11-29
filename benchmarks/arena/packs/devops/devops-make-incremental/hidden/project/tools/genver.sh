#!/bin/sh
# usage: genver.sh VERSION out.h -- writes out.h only when its content would change.
set -eu
ver=$(cat "$1")
major=${ver%%.*}
sleep 0.4
tmp="$2.tmp.$$"
{
  echo "#ifndef GEN_VERSION_H"
  echo "#define GEN_VERSION_H"
  echo "#define VERSION_STRING \"$ver\""
  echo "#define VERSION_MAJOR $major"
  echo "#endif"
} > "$tmp"
if [ -f "$2" ] && cmp -s "$tmp" "$2"; then rm -f "$tmp"; else mv "$tmp" "$2"; fi
