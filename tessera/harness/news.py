"""
News & sentiment: crypto headlines (RSS), the Fear & Greed index, and an honest
event study: does a headline's lexicon sentiment predict BTC's next 15 minutes?

Every headline is scored with a small finance lexicon (a transparent baseline, not
a language model), stamped with its publish time, and later labelled with the BTC
return from publish to +15 min (5-minute bars). The information coefficient of
sentiment vs realised return, with a bootstrap interval, says whether it helps.
"""
from __future__ import annotations

import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import numpy as np

FEEDS = {"CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
         "Cointelegraph": "https://cointelegraph.com/rss", "Decrypt": "https://decrypt.co/feed"}
POS = {"surge", "surges", "soar", "soars", "rally", "rallies", "gain", "gains", "jump", "jumps", "rise", "rises", "record",
       "high", "bull", "bullish", "approve", "approved", "approval", "inflow", "inflows", "adopt", "adoption", "buy", "buys",
       "partnership", "launch", "launches", "upgrade", "beat", "beats", "boost", "recover", "recovers", "rebound", "etf",
       "breakout", "accumulate", "accumulation", "optimism", "growth"}
NEG = {"crash", "crashes", "plunge", "plunges", "drop", "drops", "fall", "falls", "slump", "slumps", "sell", "selloff",
       "sell-off", "bear", "bearish", "hack", "hacked", "exploit", "lawsuit", "sue", "sues", "ban", "bans", "outflow",
       "outflows", "fraud", "liquidation", "liquidations", "loss", "losses", "fear", "warning", "probe", "investigation",
       "fine", "fined", "collapse", "bankrupt", "bankruptcy", "decline", "declines", "risk", "dump", "dumps", "low"}
TAGS = {"BTC": ("bitcoin", "btc"), "ETH": ("ether", "ethereum", "eth"), "SOL": ("solana", "sol"), "XRP": ("xrp", "ripple"),
        "MACRO": ("fed", "inflation", "cpi", "rates", "powell", "treasury", "tariff", "jobs")}


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (tessera research)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def sentiment(text: str) -> float:
    w = re.findall(r"[a-z\-]+", text.lower())
    p = sum(x in POS for x in w)
    n = sum(x in NEG for x in w)
    return 0.0 if p + n == 0 else (p - n) / (p + n)


def fetch_headlines() -> list:
    out = []
    for src, url in FEEDS.items():
        try:
            root = ET.fromstring(_get(url))
        except Exception:  # noqa: BLE001 - a feed being down is normal
            continue
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub = it.findtext("pubDate")
            try:
                t = int(parsedate_to_datetime(pub).timestamp() * 1000)
            except (TypeError, ValueError):
                continue
            low = title.lower()
            tags = [k for k, words in TAGS.items() if any(re.search(rf"\b{w}\b", low) for w in words)]
            out.append({"t": t, "source": src, "title": title, "link": link, "sentiment": sentiment(title), "tags": tags})
    out.sort(key=lambda x: -x["t"])
    seen, uniq = set(), []
    for h in out:
        k = h["title"].lower()[:80]
        if k not in seen:
            seen.add(k)
            uniq.append(h)
    return uniq


def fear_greed(limit: int = 60) -> list:
    import json
    try:
        d = json.loads(_get(f"https://api.alternative.me/fng/?limit={limit}"))["data"]
    except Exception:  # noqa: BLE001
        return []
    return [{"t": int(x["timestamp"]) * 1000, "value": int(x["value"]), "label": x["value_classification"]} for x in d][::-1]


class NewsBook:
    """Keeps every headline seen, labels it with BTC's forward return, scores sentiment's IC."""

    def __init__(self):
        self.items: dict = {}
        self.fng: list = []
        self.updated = 0

    def refresh(self, btc_bars: np.ndarray | None) -> None:
        for h in fetch_headlines():
            self.items.setdefault(h["title"].lower()[:80], h)
        self.fng = fear_greed() or self.fng
        self.updated = int(time.time() * 1000)
        if btc_bars is not None and len(btc_bars):
            ts, c = btc_bars[:, 0], btc_bars[:, 4]
            for h in self.items.values():
                if h.get("ret15") is not None:
                    continue
                i0 = np.searchsorted(ts, h["t"], side="right") - 1      # bar containing the publish time
                i1 = i0 + 3
                if 0 <= i0 and i1 < len(ts) and ts[i1] + 300_000 <= time.time() * 1000:
                    h["ret15"] = float((c[i1] / c[i0] - 1) * 1e4)

    def report(self) -> dict:
        items = sorted(self.items.values(), key=lambda x: -x["t"])
        lab = [h for h in items if h.get("ret15") is not None and h["sentiment"] != 0]
        out = {"headlines": items[:120], "fear_greed": self.fng, "updated": self.updated, "n_labelled": len(lab)}
        if len(lab) >= 15:
            s = np.array([h["sentiment"] for h in lab]); r = np.array([h["ret15"] for h in lab])
            ic = float(np.corrcoef(s, r)[0, 1]) if np.std(s) > 0 and np.std(r) > 0 else None
            rng = np.random.default_rng(0)
            bs = []
            for _ in range(500):
                i = rng.integers(0, len(s), len(s))
                if np.std(s[i]) > 0 and np.std(r[i]) > 0:
                    bs.append(np.corrcoef(s[i], r[i])[0, 1])
            out["ic"] = ic
            out["ic_ci"] = [float(np.percentile(bs, 5)), float(np.percentile(bs, 95))] if bs else None
            out["lean"] = {"positive_ret_bps": float(np.mean(r[s > 0])) if (s > 0).any() else None,
                           "negative_ret_bps": float(np.mean(r[s < 0])) if (s < 0).any() else None}
            out["points"] = [[float(a), float(b)] for a, b in zip(s, r)]
        return out
