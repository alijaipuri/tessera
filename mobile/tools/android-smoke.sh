#!/usr/bin/env bash
# Install the APK on the running emulator, open each tab, screenshot it, and fail on any JavaScript error
# or if live data never arrived. Run by CI inside android-emulator-runner.
set -euo pipefail
APK="$1"; OUT="$2"; PKG=io.github.alijaipuri.tessera
mkdir -p "$OUT"
adb install -r "$APK"
adb logcat -c
for tab in markets detail/BTCUSDT options record more; do
  adb shell am force-stop "$PKG"
  adb shell am start -W -n "$PKG/.MainActivity" --es tab "$tab" >/dev/null
  sleep 22
  adb shell pidof "$PKG" >/dev/null || { echo "app is not running after opening $tab"; adb logcat -d | tail -80; exit 1; }
  adb exec-out screencap -p > "$OUT/android-${tab//\//-}.png"
done
adb logcat -d > "$OUT/logcat.txt" || true
grep -E "tessera:|Uncaught|FATAL EXCEPTION" "$OUT/logcat.txt" | tee "$OUT/console.txt" || true
if grep -qE "tessera:error|Uncaught|FATAL EXCEPTION" "$OUT/logcat.txt"; then echo "errors found"; exit 1; fi
grep -q "tessera:quotes" "$OUT/logcat.txt" || { echo "no live quotes reached the app"; exit 1; }
grep -q "tessera:options" "$OUT/logcat.txt" || { echo "the options chain never loaded"; exit 1; }
grep -q "tessera:snapshot" "$OUT/logcat.txt" || { echo "the track record snapshot never loaded"; exit 1; }
echo "android smoke test passed"
