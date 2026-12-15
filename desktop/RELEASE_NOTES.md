## Tessera desktop app

Tessera now installs like any other app on **macOS** and **Windows**. You don't need Python or a terminal: download, install, open.

### Download

| Platform | Installer |
|---|---|
| macOS · Apple Silicon (M1 and later) | [**Tessera-mac-arm64.dmg**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-mac-arm64.dmg) |
| macOS · Intel | [**Tessera-mac-x64.dmg**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-mac-x64.dmg) |
| Windows 10 / 11 (64-bit) | [**Tessera-win-x64.exe**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-win-x64.exe) |

`.zip` versions of the Mac app and `SHA256SUMS.txt` are attached below.

### First launch

The builds aren't code-signed yet, so your system asks once:

- **macOS:** open the `.dmg` and drag Tessera to Applications, then open it. macOS will say it can't verify the developer: open **System Settings › Privacy & Security**, scroll down and click **Open Anyway**. On macOS 14 and earlier, right-click the app › **Open** › **Open** also works.
- **Windows:** if SmartScreen appears, click **More info › Run anyway**. The installer doesn't need administrator rights. Windows 10 needs Microsoft's WebView2 runtime, which current Windows updates already include.

On the first launch Tessera downloads 21 days of 5-minute history for 12 markets from Bybit's public API and trains its four models walk-forward, with a progress screen. That takes about 5–10 minutes, once.

### What's in it

- The full terminal in a native window, with the engine bundled. It starts and stops with the app, uses a free local port, and leaves nothing running when you close it.
- Your data (models, settings, exchange keys, trades, the forecast ledger) stays in a private folder in your user account, never inside the app: `~/Library/Application Support/Tessera` or `%APPDATA%\Tessera`. **Tessera › Open data folder** shows it.
- The engine only answers requests addressed to `localhost` and refuses anything else, including DNS-rebinding attempts from web pages.
- Paper trading by default. Orders can only ever go to Bybit's demo or testnet servers.

### Good to know

- Bybit isn't available in some countries (including the US). There, the first-launch download can't reach Bybit's data and setup will say so.
- Nothing here is financial advice.
