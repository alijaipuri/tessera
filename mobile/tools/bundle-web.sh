#!/usr/bin/env bash
# Copy the web app into a native app bundle, with the published snapshot embedded as a script so the
# track record shows even offline (a native WebView can't fetch() its own bundled files on iOS).
set -euo pipefail
W="$1"
mkdir -p "$W"
cp -R docs/app/. "$W/"
rm -f "$W/sw.js"                                   # no service worker inside a native app
{ printf 'window.TESSERA_SNAPSHOT = '; cat docs/data/snapshot.json; printf ';\n'; } > "$W/snapshot.js"
# load the bundled snapshot before app.js
python3 - "$W/index.html" <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace('<script src="app.js', '<script src="snapshot.js"></script>\n<script src="app.js', 1)
open(p, "w").write(s)
PY
grep -q 'snapshot.js' "$W/index.html"
echo "bundled web app into $W ($(du -sh "$W" | cut -f1))"
