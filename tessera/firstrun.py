"""
First-run setup: download history, run the walk-forward backfill, save the harness.

Shared by `python -m tessera harness backfill` and by the server's setup endpoint, which the desktop app
calls on its first launch so that a new user never has to open a terminal.
"""
from __future__ import annotations

import threading
import time

PROGRESS = {"running": False, "done": False, "error": None, "phase": "", "pct": 0.0, "detail": "", "t0": None}
_lock = threading.Lock()

DEFAULT_DAYS = 21


def backfill(days: float = DEFAULT_DAYS, symbols: list[str] | None = None, mode: str = "strict", primary: str = "evo",
             evolution: bool = True, on_download=None, on_progress=None):
    """Download, backfill and save. Returns (harness, rows written). Callbacks get plain progress numbers."""
    from .harness import data as D
    from .harness.engine import Config, Harness
    from .harness.store import save_state, write_db

    uni = symbols or D.load_universe()
    panel, funding = {}, {}
    for i, s in enumerate(uni):
        panel[s] = D.history(s, days)
        funding[s] = D.funding_history(s, int(panel[s][0, 0]))
        if on_download:
            on_download(i + 1, len(uni), s, len(panel[s]), len(funding[s]))
    ts, al = D.align(panel)
    h = Harness(al, ts, Config(mode=mode, primary=primary, evolution=evolution), funding=funding)
    h.backfill((lambda t, n: on_progress(h, t, n)) if on_progress else None)
    save_state(h)
    return h, write_db(h)


def _friendly(e: Exception) -> str:
    from .harness import data as D
    s = str(e)
    if D.VENUE != "bybit" and any(k in s for k in ("403", "451", "country", "restricted")):
        return f"{D.NAME}'s public market data isn't reachable from this network."
    if any(k in s for k in ("403", "CloudFront", "country", "region", "restricted")):
        return ("Bybit's public market data isn't reachable from this network. Bybit blocks some countries "
                "(including the US); try another network or a VPN-free location where Bybit is available.")
    if any(k in s.lower() for k in ("timed out", "name or service", "nodename", "urlopen error", "connection")):
        return "Couldn't download market history: check the internet connection and try again."
    return f"Setup failed: {s[:300]}"


def start(after=None, days: float = DEFAULT_DAYS) -> bool:
    """Run setup in a background thread (once). `after(harness)` runs when it finishes. False if already running."""
    from .harness import data as D
    with _lock:
        if PROGRESS["running"]:
            return False
        PROGRESS.update(running=True, done=False, error=None, phase="download", pct=0.0,
                        detail=f"Connecting to {D.NAME}…", t0=time.time())

    def on_download(i, n, sym, bars, fund):
        PROGRESS.update(phase="download", pct=0.25 * i / n, detail=f"Downloaded {sym.replace('USDT', '')} ({i} of {n})")

    def on_progress(h, t, n):
        start_t = h.cfg.warmup_days * 288
        frac = (t - start_t) / max(1, n - start_t)
        PROGRESS.update(phase="train", pct=0.25 + 0.72 * frac,
                        detail=f"Walk-forward training · {len(h.trades)} paper trades · "
                               f"{sum(h.validated.values())} of {len(h.syms)} markets validated")

    def run():
        try:
            h, _rows = backfill(days, on_download=on_download, on_progress=on_progress)
            PROGRESS.update(phase="start", pct=0.98, detail="Starting the live engine…")
            if after:
                after(h)
            PROGRESS.update(done=True, pct=1.0, phase="done", detail="Ready")
        except Exception as e:  # noqa: BLE001  shown to the user on the setup screen
            PROGRESS.update(error=_friendly(e))
        finally:
            PROGRESS["running"] = False

    threading.Thread(target=run, name="tessera-setup", daemon=True).start()
    return True
