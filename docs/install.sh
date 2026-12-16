#!/bin/bash
# Tessera installer for macOS.
#
#   curl -fsSL https://alijaipuri.github.io/tessera/install.sh | bash
#
# Downloads the latest release for this Mac (Apple Silicon or Intel), checks it against the
# release's SHA256SUMS.txt, and installs Tessera.app into /Applications (or ~/Applications).
# Because curl doesn't tag the download as "from the internet", macOS opens it without the
# "can't be opened because Apple cannot check it" prompt. Read this script before running it:
# it only downloads from github.com/alijaipuri/tessera and writes nothing outside the app folder.
set -euo pipefail

REPO="alijaipuri/tessera"
BASE="https://github.com/$REPO/releases/latest/download"
say() { printf '\033[38;2;212;183;131m==>\033[0m %s\n' "$*"; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || die "this installer is for macOS. On Windows use install.ps1; on Linux run from source (see the README)."
case "$(uname -m)" in
  arm64) ARCH=arm64 ;;
  x86_64) ARCH=x64
          # an Intel shell on Apple Silicon (Rosetta) should still get the native build
          if [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = "1" ]; then ARCH=arm64; fi ;;
  *) die "unsupported CPU $(uname -m)" ;;
esac
major=$(sw_vers -productVersion | cut -d. -f1)
[ "$major" -ge 11 ] || die "Tessera needs macOS 11 or later"

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
ZIP="Tessera-mac-$ARCH.zip"

say "Downloading $ZIP"
curl -fL --progress-bar -o "$TMP/$ZIP" "$BASE/$ZIP"
curl -fsSL -o "$TMP/SHA256SUMS.txt" "$BASE/SHA256SUMS.txt"

say "Verifying checksum"
want=$(awk -v f="$ZIP" '$2 == f || $2 == "*"f {print $1}' "$TMP/SHA256SUMS.txt")
have=$(shasum -a 256 "$TMP/$ZIP" | awk '{print $1}')
[ -n "$want" ] || die "no checksum for $ZIP in the release"
[ "$want" = "$have" ] || die "checksum mismatch: expected $want, got $have. Nothing was installed."
say "  sha256 $have  ok"

DEST="${TESSERA_DEST:-/Applications}"
[ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }
if [ -z "${TESSERA_NO_OPEN:-}" ] && pgrep -xq Tessera; then say "Quitting the running Tessera"; osascript -e 'quit app "Tessera"' || true; sleep 2; fi

say "Installing to $DEST/Tessera.app"
ditto -x -k "$TMP/$ZIP" "$TMP/app"
[ -d "$TMP/app/Tessera.app" ] || die "the download did not contain Tessera.app"
codesign --verify --deep --strict "$TMP/app/Tessera.app" || die "the app's code signature does not verify. Nothing was installed."
rm -rf "$DEST/Tessera.app"
ditto "$TMP/app/Tessera.app" "$DEST/Tessera.app"
xattr -dr com.apple.quarantine "$DEST/Tessera.app" 2>/dev/null || true

if [ -n "${TESSERA_NO_OPEN:-}" ]; then say "Installed to $DEST/Tessera.app"; exit 0; fi
say "Installed. Opening Tessera…"
open "$DEST/Tessera.app"
cat <<'MSG'

  First launch downloads three weeks of market history and trains the models (about 5–10 minutes).
  Your data lives in ~/Library/Application Support/Tessera. To uninstall, delete Tessera.app
  and that folder.
MSG
