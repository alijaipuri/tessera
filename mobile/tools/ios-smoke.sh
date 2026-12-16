#!/usr/bin/env bash
# Boot an iPhone simulator, install the app, open each tab and screenshot it. Logs are always saved. Run by CI.
set -uo pipefail
APP="$1"; OUT="$2"; BID=io.github.alijaipuri.tessera
mkdir -p "$OUT"; fail=0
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
xcrun simctl bootstatus "$UDID" -b > /dev/null
xcrun simctl install "$UDID" "$APP" || exit 1
sleep 20                                            # let SpringBoard finish settling after boot
xcrun simctl launch "$UDID" "$BID" > /dev/null; sleep 15; xcrun simctl terminate "$UDID" "$BID" || true   # warm-up launch
for tab in markets detail/BTCUSDT options record more; do
  name="${tab//\//-}"
  xcrun simctl terminate "$UDID" "$BID" 2> /dev/null || true
  out=$(xcrun simctl launch "$UDID" "$BID" -startTab "$tab" 2>&1); echo "launch $tab: $out"
  pid=$(echo "$out" | awk -F': ' '{print $2}' | tr -d ' ')
  sleep 22
  xcrun simctl io "$UDID" screenshot "$OUT/ios-$name.png" > /dev/null 2>&1
  procs=$(xcrun simctl spawn "$UDID" launchctl list 2>/dev/null || true)
  if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null && ! grep -q "$BID" <<< "$procs"; then echo "FAIL: app not running after opening $tab"; fail=1; fi
done
xcrun simctl spawn "$UDID" log show --last 10m --style compact \
  --predicate 'process == "Tessera" OR process CONTAINS "WebContent" OR eventMessage CONTAINS "Tessera"' > "$OUT/ios-log.txt" 2>&1 || true
grep -iE "crash|terminat|jetsam|exception" "$OUT/ios-log.txt" | tail -40 || true
[ $fail = 0 ] && echo "ios smoke test passed"
exit $fail
