#!/bin/bash
# deploy.sh SRC DEST [KEEP] -- publish a verified release (work in progress)
set -eu

SRC=$1
DEST=$2
KEEP=$3

VERSION=$(cat $SRC/VERSION)
if [[ ! $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "bad version" >&2
    exit 1
fi

for line in $(cat $SRC/release.manifest); do
    hash=$(echo $line | cut -d' ' -f1)
    file=$(echo $line | cut -d' ' -f3-)
    sum=$(sha256sum $SRC/$file | cut -d' ' -f1)
    if [ $sum != $hash ]; then
        echo "checksum mismatch: $file" >&2
        exit 2
    fi
done

mkdir -p $DEST/releases
mkdir $DEST/releases/$VERSION
cat $SRC/release.manifest | while read hash file; do
    mkdir -p $DEST/releases/$VERSION/$(dirname $file)
    cp $SRC/$file $DEST/releases/$VERSION/$file
done
echo $VERSION > $DEST/releases/$VERSION/RELEASE

if [ -f $SRC/hooks/pre-deploy ]; then
    cd $DEST/releases/$VERSION
    $SRC/hooks/pre-deploy
fi

ln -s releases/$VERSION $DEST/current

echo "deployed $VERSION"
ls $DEST/releases | sort -r | tail -n +$((KEEP + 1)) | while read old; do
    rm -rf $DEST/releases/$old
    echo "pruned $old"
done
