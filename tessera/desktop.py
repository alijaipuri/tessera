"""
Tessera desktop app: the terminal in a native window, with its engine bundled.

* Data (keys, settings, models, the trade database and the forecast ledger) lives in a private per-user folder,
  never inside the app: ~/Library/Application Support/Tessera, %APPDATA%\\Tessera or ~/.local/share/tessera.
* The engine listens on 127.0.0.1 only, on a free port picked at launch, and stops when the window closes.
* Local mode: the person at this computer is the administrator, no sign-in needed. Requests must be addressed
  to localhost (DNS-rebinding guard) and arrive without proxy headers.
* First launch downloads history and trains the models, with a progress screen (TESSERA_AUTOSETUP).

`python -m tessera app` runs it from source; `--selftest` starts the engine headless, checks it and exits.
"""
from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from . import __version__

SITE = "https://alijaipuri.github.io/tessera/"
RELEASES = "https://github.com/alijaipuri/tessera/releases"


def data_dir() -> str:
    sysname = platform.system()
    if sysname == "Darwin":
        base = os.path.expanduser("~/Library/Application Support/Tessera")
    elif sysname == "Windows":
        base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Tessera")
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "tessera")
    base = os.environ.get("TESSERA_HOME", base)
    os.makedirs(os.path.join(base, "data"), exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    return base


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _log_to_file(home: str) -> None:
    """A windowed app has no console: keep the engine's output in logs/tessera.log (one previous run kept)."""
    logs = os.path.join(home, "logs")
    os.makedirs(logs, exist_ok=True)
    path = os.path.join(logs, "tessera.log")
    if os.path.exists(path):
        os.replace(path, path + ".1")
    f = open(path, "a", buffering=1, encoding="utf-8")  # noqa: SIM115  lives as long as the process
    sys.stdout = sys.stderr = f


def _open_path(p: str) -> None:
    if platform.system() == "Darwin":
        subprocess.Popen(["open", p])
    elif platform.system() == "Windows":
        os.startfile(p)  # noqa: S606  (Windows only)
    else:
        subprocess.Popen(["xdg-open", p])


class Engine:
    """The FastAPI app under uvicorn, in a background thread."""

    def __init__(self, port: int):
        import uvicorn
        from .server.app import app
        self.port = port
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                                    access_log=False, log_config=None))
        self.thread = threading.Thread(target=self.server.run, name="tessera-engine", daemon=True)

    @property
    def url(self) -> str:
        return f"http://localhost:{self.port}/"

    def start(self, timeout: float = 90) -> None:
        self.thread.start()
        end = time.time() + timeout
        while time.time() < end:
            if not self.thread.is_alive():
                raise RuntimeError("the engine stopped while starting; see logs/tessera.log")
            try:
                urllib.request.urlopen(self.url + "api/auth/me", timeout=2).read()
                return
            except OSError:
                time.sleep(0.25)
        raise RuntimeError("the engine didn't start in time; see logs/tessera.log")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=8)


def _env(selftest: bool) -> None:
    os.environ.setdefault("TESSERA_AUTH", "auto")         # no accounts: the person at this computer is admin
    os.environ.setdefault("TESSERA_PUBLIC", "0")
    os.environ.setdefault("TESSERA_AUTOSETUP", "0" if selftest else "1")
    if selftest:
        os.environ.setdefault("TESSERA_LIVE", "0")
        os.environ.setdefault("TESSERA_MICRO", "0")


def selftest() -> int:
    """Headless check used by the release build: engine starts, pages and APIs answer, native book loads."""
    import tempfile
    os.environ["TESSERA_HOME"] = tempfile.mkdtemp(prefix="tessera-selftest-")
    _env(True)
    os.chdir(data_dir())
    eng = Engine(_free_port())
    eng.start()
    get = lambda p: urllib.request.urlopen(eng.url + p, timeout=10)  # noqa: E731
    me = json.load(get("api/auth/me"))
    assert me["user"] and me["user"]["role"] == "admin", me
    assert b"TESSERA" in get("").read()
    assert b"Exchange simulator" in get("hft").read()
    st = json.load(get("api/t/setup"))
    assert st["needed"] is True and st["running"] is False, st
    req = urllib.request.Request(eng.url + "api/auth/me", headers={"Host": "attacker.example"})
    assert json.load(urllib.request.urlopen(req, timeout=10))["user"] is None, "DNS-rebinding guard"
    from .native import lib
    lib()
    # options desk maths (scipy bundled) and the risk gateway, offline
    import numpy as np
    from . import options as O
    from .riskgate import Gateway
    k = np.linspace(-0.5, 0.5, 21)
    p, rmse = O.fit_svi(k, np.sqrt(O.svi_w([0.01, 0.08, -0.4, 0.02, 0.15], k) / 0.25), 0.25)
    assert rmse is not None and rmse < 1e-2, rmse
    assert b"Options" in get("").read() and b"opts.js" in get("").read()
    g = Gateway(os.path.join(os.environ["TESSERA_HOME"], "gw-selftest.json"))
    r = g.check({"symbol": "X", "side": 1, "qty": 1e6, "price": 1.0}, {"quote": {"bid": 1, "ask": 1}, "quote_age_s": 0, "equity": 1e4}, dry_run=True)
    assert "fat finger" in r["failed"], r
    eng.stop()
    print(f"Tessera {__version__} selftest ok ({platform.system()} {platform.machine()})")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        return selftest()
    if "--version" in argv:
        print(__version__)
        return 0
    home = data_dir()
    os.chdir(home)                                        # every data/... path now resolves to the user folder
    if getattr(sys, "frozen", False) or "--log-file" in argv:
        _log_to_file(home)
    _env(False)
    print(f"Tessera {__version__} starting · data in {home}")

    import webview
    eng = Engine(_free_port())
    try:
        eng.start()
    except Exception as e:  # noqa: BLE001
        print("engine failed:", e)
        webview.create_window("Tessera", html=f"<body style='background:#090d15;color:#ece6d8;font:14px sans-serif;padding:40px'>"
                              f"<h2>Tessera couldn't start</h2><p>{e}</p><p>Log: {home}/logs/tessera.log</p></body>")
        webview.start()
        return 1

    print(f"engine ready at {eng.url}")
    from webview.menu import Menu, MenuAction, MenuSeparator
    menu = [Menu("Tessera", [MenuAction("Open data folder", lambda: _open_path(home)),
                             MenuAction("Open log file", lambda: _open_path(os.path.join(home, "logs"))),
                             MenuSeparator(),
                             MenuAction("Website", lambda: webbrowser.open(SITE)),
                             MenuAction("Check for updates", lambda: webbrowser.open(RELEASES)),
                             MenuSeparator(),
                             MenuAction(f"Version {__version__}", lambda: None)])]
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.create_window("Tessera", eng.url, width=1600, height=1000, min_size=(1180, 740), background_color="#090d15",
                          text_select=True)
    webview.start(menu=menu, private_mode=False, storage_path=os.path.join(home, "webview"))
    print("window closed; stopping engine")
    eng.stop()
    os._exit(0)                                           # live feeds run in daemon threads: leave nothing behind


if __name__ == "__main__":
    sys.exit(main())
