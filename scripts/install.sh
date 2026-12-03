#!/bin/sh
# soma installer.
#
#   curl -fsSL https://raw.githubusercontent.com/ra1ncandy/soma/main/scripts/install.sh | sh
#
# Environment:
#   SOMA_VERSION           release tag to install (default: latest), e.g. v0.1.0
#   SOMA_INSTALL_DIR       where to put the binaries (default: $HOME/.local/bin); no sudo is used
#   SOMA_INSTALL_BASE_URL  override the releases base URL (testing/mirrors). Layout:
#                            $BASE/download/<tag>/<file>   and   $BASE/latest -> redirect to $BASE/tag/<tag>
#
# Installs `soma` and `soma-bridge-discord` after verifying the archive against SHA256SUMS.

set -eu

REPO="ra1ncandy/soma"
BASE="${SOMA_INSTALL_BASE_URL:-https://github.com/${REPO}/releases}"
BASE="${BASE%/}"
INSTALL_DIR="${SOMA_INSTALL_DIR:-${HOME:-}/.local/bin}"

say() { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

# ---- platform ---------------------------------------------------------------
uname_s=$(uname -s 2>/dev/null || echo unknown)
uname_m=$(uname -m 2>/dev/null || echo unknown)

case "$uname_s" in
  Linux) OS=linux ;;
  Darwin) OS=darwin ;;
  MINGW* | MSYS* | CYGWIN* | Windows_NT)
    die "soma does not run natively on Windows. Install WSL2 (https://learn.microsoft.com/windows/wsl/install) and run this installer inside it." ;;
  *) die "unsupported operating system '$uname_s' (supported: Linux, macOS; on Windows use WSL2)" ;;
esac

case "$uname_m" in
  x86_64 | amd64) ARCH=amd64 ;;
  aarch64 | arm64) ARCH=arm64 ;;
  *) die "unsupported CPU architecture '$uname_m' (supported: amd64, arm64)" ;;
esac

[ -n "$INSTALL_DIR" ] || die "cannot determine install directory: set SOMA_INSTALL_DIR"

# ---- tools ------------------------------------------------------------------
if command -v curl >/dev/null 2>&1; then
  DL=curl
elif command -v wget >/dev/null 2>&1; then
  DL=wget
else
  die "need curl or wget to download soma"
fi
command -v tar >/dev/null 2>&1 || die "need tar to unpack the release"

fetch() { # fetch URL DEST
  if [ "$DL" = curl ]; then
    curl -fsSL --retry 2 -o "$2" "$1"
  else
    wget -q -O "$2" "$1"
  fi
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    die "need sha256sum or shasum to verify the download"
  fi
}

latest_tag() {
  if [ "$DL" = curl ]; then
    url=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$BASE/latest") || return 1
  else
    url=$(wget --max-redirect=0 -S -O /dev/null "$BASE/latest" 2>&1 | awk 'tolower($1) == "location:" {print $2}' | tail -n 1 | tr -d '\r') || return 1
  fi
  tag=${url##*/}
  case "$tag" in
    "" | latest) return 1 ;;
  esac
  printf '%s\n' "$tag"
}

# ---- resolve version --------------------------------------------------------
TAG="${SOMA_VERSION:-}"
if [ -z "$TAG" ]; then
  TAG=$(latest_tag) || die "could not determine the latest release (is there a published release at $BASE?). Set SOMA_VERSION=vX.Y.Z to pin one."
fi
case "$TAG" in
  v*) ;;
  [0-9]*) TAG="v$TAG" ;;
esac

NAME="soma-${TAG}-${OS}-${ARCH}"
ARCHIVE="${NAME}.tar.gz"

TMP=$(mktemp -d 2>/dev/null || mktemp -d -t soma-install) || die "cannot create a temporary directory"
trap 'rm -rf "$TMP"' EXIT INT HUP TERM

say "Installing soma ${TAG} (${OS}/${ARCH}) to ${INSTALL_DIR}"

fetch "$BASE/download/$TAG/$ARCHIVE" "$TMP/$ARCHIVE" || die "download failed: $BASE/download/$TAG/$ARCHIVE"
fetch "$BASE/download/$TAG/SHA256SUMS" "$TMP/SHA256SUMS" || die "download failed: $BASE/download/$TAG/SHA256SUMS"

# ---- verify -----------------------------------------------------------------
want=$(awk -v f="$ARCHIVE" '{n=$2; sub(/^\*/, "", n); if (n == f) {print $1; exit}}' "$TMP/SHA256SUMS")
[ -n "$want" ] || die "$ARCHIVE is not listed in SHA256SUMS; refusing to install"
got=$(sha256_of "$TMP/$ARCHIVE")
if [ "$got" != "$want" ]; then
  die "checksum mismatch for $ARCHIVE (expected $want, got $got); refusing to install"
fi
say "Checksum OK."

# ---- unpack and install -----------------------------------------------------
tar -xzf "$TMP/$ARCHIVE" -C "$TMP" || die "could not unpack $ARCHIVE"
SRC="$TMP/$NAME"
for bin in soma soma-bridge-discord; do
  [ -f "$SRC/$bin" ] || die "$ARCHIVE does not contain $NAME/$bin"
done

mkdir -p "$INSTALL_DIR" || die "cannot create $INSTALL_DIR (set SOMA_INSTALL_DIR to a writable directory)"
for bin in soma soma-bridge-discord; do
  # Copy next to the destination, then rename: replaces a running binary atomically.
  cp "$SRC/$bin" "$INSTALL_DIR/.$bin.new.$$" || die "cannot write to $INSTALL_DIR"
  chmod 0755 "$INSTALL_DIR/.$bin.new.$$"
  mv -f "$INSTALL_DIR/.$bin.new.$$" "$INSTALL_DIR/$bin"
done
say "Installed: $INSTALL_DIR/soma, $INSTALL_DIR/soma-bridge-discord"

# ---- hints ------------------------------------------------------------------
case ":${PATH:-}:" in
  *":$INSTALL_DIR:"*) ;;
  *)
    say ""
    say "$INSTALL_DIR is not on your PATH. Add it, for example:"
    say "  echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> ~/.profile   # then open a new shell"
    ;;
esac

if [ "$OS" = linux ] && ! command -v bwrap >/dev/null 2>&1; then
  say ""
  warn "bwrap (bubblewrap) was not found. soma's shell tools run inside a bubblewrap sandbox and fail closed without it."
  warn "Install it first, e.g.:  sudo apt install bubblewrap   |   sudo dnf install bubblewrap   |   sudo pacman -S bubblewrap"
fi

say ""
say "Next: run 'soma login' to set up a model provider, then 'soma ask \"hello\"'."
