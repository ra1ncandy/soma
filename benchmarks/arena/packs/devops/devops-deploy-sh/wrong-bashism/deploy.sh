#!/bin/sh
# deploy.sh SRC DEST [KEEP]
set -eu

usage() {
    echo "usage: deploy.sh SRC DEST [KEEP]" >&2
    exit 64
}

fail() {
    echo "deploy.sh: $*" >&2
    exit 2
}

[ $# -ge 2 ] && [ $# -le 3 ] || usage
src=$1
dest=$2
keep=${3:-3}
[ -d "$src" ] || usage
case $keep in
    '' | *[!0-9]*) usage ;;
esac
[ "$keep" -ge 1 ] || usage

vre='^[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*$'
srcabs=$(cd -- "$src" && pwd -P)

[ -f "$src/VERSION" ] || fail "no VERSION"
IFS= read -r version < "$src/VERSION" || true
printf '%s\n' "$version" | grep -q "$vre" || fail "bad VERSION"
[ -f "$src/release.manifest" ] || fail "no manifest"

# Pass 1: verify everything before touching DEST.
count=0
while IFS= read -r line || [ -n "$line" ]; do
    [ -n "$line" ] || continue
    hash=${line%%  *}
    path=${line#*  }
    [ "$hash" != "$line" ] || fail "malformed manifest line"
    [[ ${#hash} == 64 ]] || fail "malformed hash"
    case $hash in *[!0-9a-f]*) fail "malformed hash" ;; esac
    case $path in
        '' | /* | .. | ../* | */.. | */../*) fail "bad path in manifest" ;;
    esac
    [ -f "$src/$path" ] || fail "missing file: $path"
    actual=$(sha256sum < "$src/$path")
    actual=${actual%% *}
    [ "$actual" = "$hash" ] || fail "checksum mismatch: $path"
    count=$((count + 1))
done < "$src/release.manifest"
[ "$count" -gt 0 ] || fail "empty manifest"

# Stage.
mkdir -p -- "$dest/releases"
stage=$dest/releases/.stage.$$
trap 'rm -rf -- "$stage"' EXIT
rm -rf -- "$stage"
mkdir -- "$stage"
while IFS= read -r line || [ -n "$line" ]; do
    [ -n "$line" ] || continue
    path=${line#*  }
    parent=$(dirname -- "$path")
    mkdir -p -- "$stage/$parent"
    cp -- "$src/$path" "$stage/$path"
done < "$src/release.manifest"
printf '%s\n' "$version" > "$stage/RELEASE"

if [ -f "$srcabs/hooks/pre-deploy" ]; then
    if ! (cd -- "$stage" && DEPLOY_VERSION=$version sh "$srcabs/hooks/pre-deploy"); then
        echo "deploy.sh: pre-deploy hook failed" >&2
        exit 3
    fi
fi

rel=$dest/releases/$version
rm -rf -- "$rel"
mv -- "$stage" "$rel"
rm -f -- "$dest/current"
ln -s -- "releases/$version" "$dest/current"

# Prune: keep the newest KEEP versions and the one just deployed.
printf 'deployed %s (%d files)\n' "$version" "$count"
all=
for d in "$dest/releases"/*; do
    [ -d "$d" ] || continue
    name=${d##*/}
    printf '%s\n' "$name" | grep -q "$vre" || continue
    all="$all$name
"
done
[ -n "$all" ] || exit 0
newest=$(printf '%s' "$all" | sort -t. -k1,1nr -k2,2nr -k3,3nr | head -n "$keep")
doomed=$(printf '%s' "$all" | sort -t. -k1,1n -k2,2n -k3,3n)
printf '%s\n' "$doomed" | while IFS= read -r name; do
    [ "$name" != "$version" ] || continue
    if printf '%s\n' "$newest" | grep -qx -- "$name"; then continue; fi
    rm -rf -- "$dest/releases/$name"
    echo "pruned $name"
done
