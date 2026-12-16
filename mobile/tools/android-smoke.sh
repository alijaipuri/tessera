#!/usr/bin/env bash
# Install the APK on the running emulator, open each tab, screenshot it, and fail on a crash, a JavaScript
# error, or if live data never arrived. Logs are always saved. Run by CI inside android-emulator-runner.
set -uo pipefail
APK="$1"; OUT="$2"; PKG=io.github.alijaipuri.tessera
mkdir -p "$OUT"; fail=0
adb install -r "$APK" || exit 1
adb logcat -c
# warm-up: the emulator's very first WebView start compiles its software GPU pipeline
adb shell am start -W -n "$PKG/.MainActivity" > /dev/null; sleep 25; adb shell am force-stop "$PKG"
for tab in markets detail/BTCUSDT options record more; do
  name="${tab//\//-}"
  adb shell am force-stop "$PKG"
  adb shell am start -W -n "$PKG/.MainActivity" --es tab "$tab" > "$OUT/start-$name.txt" 2>&1
  sleep 22
  adb exec-out screencap -p > "$OUT/android-$name.png"
  pid=$(adb shell pidof "$PKG" | tr -d '\r' || true)
  if [ -n "$pid" ] && ! adb logcat -d | grep -qE " $pid +$pid I chromium: .*tessera:(quotes|snapshot)"; then
    echo "FAIL: $tab: the page loaded no data"; fail=1
  fi
  if [ -z "$pid" ]; then
    echo "FAIL: app not running after opening $tab"; fail=1
    adb logcat -d | grep -E "ActivityManager.*Killing .*$PKG" | tail -3
  fi
done
adb logcat -d > "$OUT/logcat.txt" 2>&1
# Only Tessera's own page console and Tessera's own process count; the emulator's system apps log
# unrelated crashes and exceptions of their own.
grep -E "chromium.*CONSOLE|I Tessera|W Tessera" "$OUT/logcat.txt" > "$OUT/console.txt" || true
grep -A3 "FATAL EXCEPTION" "$OUT/logcat.txt" | grep -B1 -A2 "Process: $PKG" > "$OUT/crash.txt" || true
cat "$OUT/console.txt" | cut -c1-220
grep -E "CONSOLE.*(tessera:error|Uncaught)" "$OUT/console.txt" && { echo "FAIL: JavaScript error in the app"; fail=1; }
[ -s "$OUT/crash.txt" ] && { cat "$OUT/crash.txt"; echo "FAIL: the app crashed"; fail=1; }
grep -q "web renderer gone" "$OUT/logcat.txt" && { echo "FAIL: the web renderer died"; fail=1; }
for m in tessera:quotes tessera:options tessera:snapshot; do grep -q "$m" "$OUT/logcat.txt" || { echo "FAIL: no $m"; fail=1; }; done
[ $fail = 0 ] && echo "android smoke test passed"; echo "result: fail=$fail" > "$OUT/result.txt"
exit $fail
