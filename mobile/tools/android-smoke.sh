#!/usr/bin/env bash
# Install the APK on the running emulator, open each tab, screenshot it, and fail on a crash, a JavaScript
# error, or if live data never arrived. Logs are always saved. Run by CI inside android-emulator-runner.
set -uo pipefail
APK="$1"; OUT="$2"; PKG=io.github.alijaipuri.tessera
mkdir -p "$OUT"; fail=0
adb install -r "$APK" || exit 1
adb logcat -c
for tab in markets detail/BTCUSDT options record more; do
  name="${tab//\//-}"
  adb shell am force-stop "$PKG"
  adb shell am start -W -n "$PKG/.MainActivity" --es tab "$tab" > "$OUT/start-$name.txt" 2>&1
  sleep 22
  adb exec-out screencap -p > "$OUT/android-$name.png"
  if ! adb shell pidof "$PKG" > /dev/null; then echo "FAIL: app not running after opening $tab"; fail=1; fi
done
adb logcat -d > "$OUT/logcat.txt" 2>&1
grep -E "tessera:|Uncaught|FATAL|AndroidRuntime|render process|Renderer process|crash" "$OUT/logcat.txt" > "$OUT/console.txt" || true
cat "$OUT/console.txt"
grep -qE "tessera:error|Uncaught|FATAL EXCEPTION" "$OUT/logcat.txt" && { echo "FAIL: errors in the log"; fail=1; }
for m in tessera:quotes tessera:options tessera:snapshot; do grep -q "$m" "$OUT/logcat.txt" || { echo "FAIL: no $m"; fail=1; }; done
[ $fail = 0 ] && echo "android smoke test passed"
exit $fail
