#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
VERSION=$(cat VERSION)
mkdir -p dist
STAGE=$(mktemp -d)
mkdir "$STAGE/ledgerly-$VERSION"
cp -r src/ledgerly "$STAGE/ledgerly-$VERSION/"
find "$STAGE" -name __pycache__ -type d -prune -exec rm -rf {} +
printf 'version=%s\nbuild=%s\n' "$VERSION" "${BUILD_NUMBER:-0}" > "$STAGE/ledgerly-$VERSION/BUILD_INFO"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - -C "$STAGE" "ledgerly-$VERSION" | gzip -n > "dist/ledgerly-$VERSION.tar.gz"
(cd dist && sha256sum "ledgerly-$VERSION.tar.gz" > SHA256SUMS)
rm -rf "$STAGE"
