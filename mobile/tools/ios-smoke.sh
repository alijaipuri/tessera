#!/usr/bin/env bash
# Boot an iPhone simulator, install the app, open each tab and screenshot it. Run by CI.
set -euo pipefail
APP="$1"; OUT="$2"; BID=io.github.alijaipuri.tessera
mkdir -p "$OUT"
UDID=$(xcrun simctl list devices available -j | python3 -c '
import json, sys
d = json.load(sys.stdin)["devices"]
rt = sorted((k for k in d if "iOS" in k), key=lambda k: [int(x) for x in k.rsplit("iOS-", 1)[1].split("-")])
for k in reversed(rt):
    ph = [x for x in d[k] if x["name"].startswith("iPhone") and "Pro" in x["name"] and "Max" not in x["name"]] or [x for x in d[k] if x["name"].startswith("iPhone")]
    if ph:
        print(ph[0]["udid"]); break')
echo "simulator $UDID"
xcrun simctl boot "$UDID" || true
xcrun simctl bootstatus "$UDID" -b
xcrun simctl install "$UDID" "$APP"
for tab in markets detail/BTCUSDT options record more; do
  xcrun simctl terminate "$UDID" "$BID" 2>/dev/null || true
  xcrun simctl launch "$UDID" "$BID" -startTab "$tab"
  sleep 22
  xcrun simctl spawn "$UDID" launchctl list | grep -q "$BID" || { echo "app is not running after opening $tab"; exit 1; }
  xcrun simctl io "$UDID" screenshot "$OUT/ios-${tab//\//-}.png"
done
echo "ios smoke test passed"
