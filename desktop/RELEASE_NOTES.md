## Install

**Easiest, with no security prompt.** Paste one line. It downloads this release, checks its SHA-256 and installs it.

| | |
|---|---|
| macOS (Terminal) | `curl -fsSL https://alijaipuri.github.io/tessera/install.sh \| bash` |
| Windows (PowerShell) | `irm https://alijaipuri.github.io/tessera/install.ps1 \| iex` |

**Or download a file:**

| Platform | File |
|---|---|
| macOS · Apple Silicon (M1 and later) | `Tessera-mac-arm64.dmg` (or `.zip`) |
| macOS · Intel | `Tessera-mac-x64.dmg` (or `.zip`) |
| Windows 10 / 11, 64-bit | `Tessera-win-x64.exe` |
| Android 7+ | `Tessera-android.apk` |
| iPhone / iPad | open https://alijaipuri.github.io/tessera/app/ in Safari › Share › *Add to Home Screen*, or sideload `Tessera-ios-unsigned.ipa` with AltStore / Sideloadly |

### If your system says it can't open Tessera

These builds aren't signed with a paid Apple Developer ID or Windows certificate yet, so a file downloaded **in a browser** gets a one-time warning. The one-line installer avoids it.
- **macOS 15+:** open Tessera once, then go to System Settings › Privacy & Security › **Open Anyway**. Or run `xattr -dr com.apple.quarantine /Applications/Tessera.app`.
- **Windows:** SmartScreen › **More info › Run anyway**.
- **Android:** allow your browser to install apps when it asks.

## What's new in 0.7.1

- **Guidebook.** A step-by-step guide to using Tessera, followed by a reference to every screen, button, command and setting. It's on the website, in the README, and in the phone app's **More** tab.
- **Full terminal in the browser.** The website links to a live, read-only copy of the full terminal; nothing to install.
- **OKX market data.** Set `TESSERA_VENUE=okx` to use OKX public data where Bybit isn't reachable.

## What's new in 0.7.0

- **Options & volatility desk (F12).** A live implied-vol surface built from 1,000+ Deribit options, with Bybit as the fallback:
  - a raw-SVI smile for each expiry;
  - the 10Δ/25Δ/ATM desk grid, with risk reversals and butterflies;
  - term structure and forward vols;
  - static-arbitrage checks: Durrleman, calendar, put-call parity, and spread/fly crossings after fees;
  - the market-implied distribution ("chance BTC ends above X");
  - dealer gamma by strike, and realized vs implied vol.
- **Pre-trade risk gateway.** Every live order passes ten independent, timed checks before it is sent: kill switch, allowlist, stale data, price collar, fat finger, gross exposure, order throttle, duplicates and daily loss. A daily-loss breach trips the kill switch. You can edit the limits and dry-run a test order on the Execution screen.
- **Phone apps.** Android APK, iOS (installed from the web, or sideloaded) and an installable web app: live markets with charts, the options desk and the verified track record. The phone app is read-only.
- **One-line installers** for macOS and Windows that verify checksums and avoid the unsigned-download prompt.
- **Testing.** Every app is built and tested by CI:
  - the desktop apps pass a self-test that now also covers the options maths and the gateway;
  - the Android app is opened tab by tab on an Android 14 emulator;
  - the iOS app is opened tab by tab on an iPhone simulator.

## Notes

- First launch on a computer downloads three weeks of market history and trains the models (about 5–10 minutes, once). It needs a network where Bybit's public API is reachable; Bybit isn't available in some countries, including the US.
- Your data lives in `~/Library/Application Support/Tessera` (macOS) or `%APPDATA%\Tessera` (Windows), never inside the app.
- Trading is paper by default. Venue execution only goes to Bybit's demo and testnet servers.
- `SHA256SUMS.txt` lists the checksum of every file.
