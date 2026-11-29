#!/bin/sh
set -eu
VERSION=$(cat VERSION)
mkdir -p dist
STAGE=$(mktemp -d)
mkdir "$STAGE/ledgerly-$VERSION"
cp -r src/ledgerly "$STAGE/ledgerly-$VERSION/"
printf 'version=%s\nbuild=%s\n' "$VERSION" "$BUILD_NUMBER" > "$STAGE/ledgerly-$VERSION/BUILD_INFO"
tar -czf "dist/ledgerly-$VERSION.tar.gz" -C "$STAGE" .
sha256sum dist/*.tar.gz > dist/SHA256SUMS
rm -rf "$STAGE"
