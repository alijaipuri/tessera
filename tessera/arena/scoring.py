"""
Forecast Arena: the harness's scoring engine applied outside markets.

Weather: Open-Meteo archives the forecasts it *issued* 1-5 days before each hour
(previous-runs API). We score the precipitation probability issued N days ahead
against whether it actually rained (> 0.1 mm that hour), and the temperature
forecast error by lead time. Climatology = the city's own rain frequency.

Prediction markets: Manifold resolved binary markets. The crowd's probability a
fixed time before close (from the bet history) is scored against the resolution.

Same proper scores (Brier, log loss), reliability diagram, skill vs climatology
and bootstrap CI as the trading harness.
"""
from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request

import numpy as np

from ..harness import metrics as M

CITIES = {"London": (51.51, -0.13), "New York": (40.71, -74.01), "Mumbai": (19.08, 72.88), "Tokyo": (35.68, 139.69),
          "Singapore": (1.35, 103.82), "Chicago": (41.88, -87.63), "Sydney": (-33.87, 151.21), "Frankfurt": (50.11, 8.68)}
LEADS = (1, 2, 3, 5)


def _get(url: str, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "tessera-arena"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _score(p: np.ndarray, y: np.ndarray) -> dict:
    ok = np.isfinite(p) & np.isfinite(y)
    p, y = np.clip(p[ok], 0, 1), y[ok]
    if len(y) < 20:
        return {"n": int(len(y))}
    clim = y.mean()
    brier = float(np.mean((p - y) ** 2))
    brier_c = float(np.mean((clim - y) ** 2))
    pe = np.clip(p, 1e-3, 1 - 1e-3)
    ll = float(-np.mean(y * np.log(pe) + (1 - y) * np.log(1 - pe)))
    rel, ece = M.reliability(p, y.astype(float))
    rng = np.random.default_rng(0)
    bs = []
    for _ in range(400):
        i = rng.integers(0, len(y), len(y))
        bc = np.mean((y[i].mean() - y[i]) ** 2)
        if bc > 0:
            bs.append(1 - np.mean((p[i] - y[i]) ** 2) / bc)
    return {"n": int(len(y)), "brier": brier, "brier_clim": brier_c, "skill": 1 - brier / brier_c if brier_c > 0 else None,
            "skill_ci": [float(np.percentile(bs, 5)), float(np.percentile(bs, 95))] if bs else None, "log_loss": ll,
            "base_rate": float(clim), "reliability": rel, "ece": ece, "auc": M.auc(p, y.astype(float))}


def weather(past_days: int = 60) -> dict:
    hourly = ["precipitation", "temperature_2m"] + [f"precipitation_probability_previous_day{d}" for d in LEADS] + \
             [f"temperature_2m_previous_day{d}" for d in LEADS]
    pooled = {d: ([], []) for d in LEADS}
    cities = []
    for name, (lat, lon) in CITIES.items():
        q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "hourly": ",".join(hourly),
                                    "past_days": past_days, "forecast_days": 1, "timezone": "UTC"})
        try:
            d = _get(f"https://previous-runs-api.open-meteo.com/v1/forecast?{q}")["hourly"]
        except Exception:  # noqa: BLE001
            continue
        t = d["time"]
        now = time.strftime("%Y-%m-%dT%H:00", time.gmtime())
        past = np.array([x < now for x in t])
        rain = np.array([np.nan if v is None else float(v > 0.1) for v in d["precipitation"]])
        temp = np.array([np.nan if v is None else v for v in d["temperature_2m"]], dtype=float)
        row = {"city": name, "rain_rate": float(np.nanmean(rain[past])), "leads": []}
        for L in LEADS:
            p = np.array([np.nan if v is None else v / 100 for v in d[f"precipitation_probability_previous_day{L}"]], dtype=float)
            tf = np.array([np.nan if v is None else v for v in d[f"temperature_2m_previous_day{L}"]], dtype=float)
            s = _score(p[past], rain[past])
            err = tf[past] - temp[past]
            s["temp_mae"] = float(np.nanmean(np.abs(err))) if np.isfinite(err).any() else None
            s["temp_bias"] = float(np.nanmean(err)) if np.isfinite(err).any() else None
            s.pop("reliability", None)
            row["leads"].append({"lead_days": L, **s})
            pooled[L][0].append(p[past]); pooled[L][1].append(rain[past])
        cities.append(row)
    pool = []
    for L in LEADS:
        if pooled[L][0]:
            s = _score(np.concatenate(pooled[L][0]), np.concatenate(pooled[L][1]))
            pool.append({"lead_days": L, **s})
    return {"source": "Open-Meteo previous-runs API (best-match model)", "past_days": past_days,
            "event": "precipitation > 0.1 mm in the hour", "pooled": pool, "cities": cities,
            "note": "Hourly outcomes are autocorrelated, so intervals are optimistic; climatology is the in-sample "
                    "rain frequency (a slightly unfair, strong baseline)."}


def manifold(n_markets: int = 150, lead_days: float = 7.0) -> dict:
    """Crowd probability `lead_days` before close vs resolution, on resolved binary markets."""
    q = urllib.parse.urlencode({"term": "", "filter": "resolved", "contractType": "BINARY", "sort": "most-popular",
                                "limit": n_markets})
    mk = _get(f"https://api.manifold.markets/v0/search-markets?{q}")
    from concurrent.futures import ThreadPoolExecutor

    def one(m):
        if m.get("resolution") not in ("YES", "NO") or not m.get("closeTime"):
            return None
        cut = min(m["closeTime"], m.get("resolutionTime") or m["closeTime"]) - lead_days * 86_400_000
        if cut <= m["createdTime"]:
            return None
        try:   # the last bet placed before the cut-off: the crowd's probability at that moment
            bets = _get(f"https://api.manifold.markets/v0/bets?contractId={m['id']}&limit=1&beforeTime={int(cut)}", timeout=10)
        except Exception:  # noqa: BLE001
            return None
        if not bets or bets[0].get("probAfter") is None:
            return None
        return {"question": m["question"], "url": m.get("url"), "p": float(bets[0]["probAfter"]),
                "y": 1.0 if m["resolution"] == "YES" else 0.0, "volume": m.get("volume")}

    with ThreadPoolExecutor(8) as ex:
        rows = [r for r in ex.map(one, mk) if r]
    p = np.array([r["p"] for r in rows]); y = np.array([r["y"] for r in rows])
    return {"source": "Manifold Markets API (resolved binary markets, most popular)", "lead_days": lead_days,
            "score": _score(p, y) if len(rows) else {"n": 0}, "markets": rows[:80]}
