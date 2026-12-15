"""Alerts: an in-app inbox plus optional push to Telegram or a Discord/Slack webhook.

Sources are the harness's own event log (trades, validation gained/lost, drift alarms, promotions, errors)
and the live engine's health. Nothing is pushed anywhere unless the user configures a destination.
Destinations are restricted to Telegram's bot API and Discord/Slack webhook hosts; tokens live in
data/.env (mode 0600) and are never returned to the browser (only whether they are set).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from collections import deque

from . import db
from .broker.bybit import load_env, save_env

PUSH_HOSTS = {"api.telegram.org", "discord.com", "discordapp.com", "hooks.slack.com"}
LEVELS = ("trade", "good", "warn", "error", "info")
DEFAULT_PUSH = "trade,good,warn,error"
KEYWORDS_INFO = ("promoted", "promote", "champion", "started", "kill")


def _host_ok(url: str) -> bool:
    u = urllib.parse.urlparse(url)
    return u.scheme == "https" and (u.hostname or "") in PUSH_HOSTS


class Alerts:
    def __init__(self):
        self.inbox: deque = deque(maxlen=400)
        self.seq = 0
        self.lock = threading.Lock()
        self._seen_key = None
        self._push_times: deque = deque(maxlen=60)
        self.push_log: deque = deque(maxlen=50)
        self._engine_status = None

    # ------------------------------------------------------------ config
    @staticmethod
    def config() -> dict:
        env = load_env()
        tok, chat, hook = env.get("TESSERA_TG_TOKEN", ""), env.get("TESSERA_TG_CHAT", ""), env.get("TESSERA_WEBHOOK", "")
        return {"telegram": {"configured": bool(tok and chat), "token_last4": tok[-4:] if tok else None, "chat": chat or None},
                "webhook": {"configured": bool(hook), "host": urllib.parse.urlparse(hook).hostname if hook else None},
                "levels": env.get("TESSERA_ALERT_LEVELS", DEFAULT_PUSH).split(",")}

    @staticmethod
    def set_config(body: dict) -> dict:
        upd = {}
        if body.get("tg_token") is not None:
            upd["TESSERA_TG_TOKEN"] = body["tg_token"].strip()
        if body.get("tg_chat") is not None:
            upd["TESSERA_TG_CHAT"] = str(body["tg_chat"]).strip()
        if body.get("webhook") is not None:
            w = body["webhook"].strip()
            if w and not _host_ok(w):
                raise ValueError("webhook must be an https Discord or Slack webhook URL")
            upd["TESSERA_WEBHOOK"] = w
        if body.get("levels") is not None:
            lv = [x for x in body["levels"] if x in LEVELS]
            upd["TESSERA_ALERT_LEVELS"] = ",".join(lv)
        save_env(upd)
        return Alerts.config()

    # ------------------------------------------------------------ ingest
    def add(self, level: str, text: str, t: int | None = None, source: str = "engine", push: bool = True) -> dict:
        with self.lock:
            self.seq += 1
            a = {"id": self.seq, "t": t or int(time.time() * 1000), "level": level, "text": text, "source": source}
            self.inbox.appendleft(a)
        try:
            db.save_alert(a)
        except Exception:  # noqa: BLE001  the inbox still works without the database
            pass
        if push:
            self._maybe_push(a)
        return a

    def ingest_harness(self, h, push: bool = True) -> int:
        """Pick up harness log events written since the last call."""
        ev = h.events
        if not ev:
            return 0
        if self._seen_key is None:               # first call: mark everything already logged as seen
            self._seen_key = (ev[-1]["t"], ev[-1]["text"])
            return 0
        k = len(ev) - 1
        while k >= 0 and (ev[k]["t"], ev[k]["text"]) != self._seen_key:
            k -= 1
        new = ev[k + 1:] if k >= 0 else ev[-20:]
        for e in new:
            lvl = e["level"]
            if lvl == "info" and not any(w in e["text"].lower() for w in KEYWORDS_INFO):
                continue
            self.add(lvl, e["text"], e["t"], "harness", push)
        if new:
            self._seen_key = (new[-1]["t"], new[-1]["text"])
        return len(new)

    def watch_engine(self, eng) -> None:
        st = getattr(eng, "status", None)
        if st != self._engine_status:
            if st == "error":
                self.add("error", f"Live engine error: {eng.last_error}", source="system")
            elif self._engine_status == "error" and st == "live":
                self.add("good", "Live engine recovered", source="system")
            self._engine_status = st

    # ------------------------------------------------------------ push
    def _maybe_push(self, a: dict) -> None:
        cfg = load_env()
        if a["level"] not in cfg.get("TESSERA_ALERT_LEVELS", DEFAULT_PUSH).split(","):
            return
        if not (cfg.get("TESSERA_TG_TOKEN") or cfg.get("TESSERA_WEBHOOK")):
            return
        now = time.time()
        while self._push_times and now - self._push_times[0] > 60:
            self._push_times.popleft()
        if len(self._push_times) >= 20:
            self.push_log.appendleft({"t": int(now * 1000), "ok": False, "why": "rate limit (20/min)"})
            return
        self._push_times.append(now)
        threading.Thread(target=self._send, args=(a, cfg), daemon=True).start()

    def _send(self, a: dict, cfg: dict) -> list:
        text = f"Tessera · {a['level'].upper()} · {time.strftime('%H:%M:%S', time.gmtime(a['t'] / 1000))} UTC\n{a['text']}"
        results = []
        tok, chat, hook = cfg.get("TESSERA_TG_TOKEN"), cfg.get("TESSERA_TG_CHAT"), cfg.get("TESSERA_WEBHOOK")
        if tok and chat:
            results.append(self._post(f"https://api.telegram.org/bot{tok}/sendMessage",
                                      {"chat_id": chat, "text": text, "disable_web_page_preview": True}, "telegram"))
        if hook:
            body = {"text": text} if "slack" in (urllib.parse.urlparse(hook).hostname or "") else {"content": text}
            results.append(self._post(hook, body, "webhook"))
        return results

    def _post(self, url: str, body: dict, kind: str) -> dict:
        if not _host_ok(url):
            r = {"kind": kind, "ok": False, "why": "destination not allowed"}
        else:
            try:
                req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json", "User-Agent": "tessera-alerts"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    r = {"kind": kind, "ok": 200 <= resp.status < 300, "status": resp.status}
            except urllib.error.HTTPError as e:
                r = {"kind": kind, "ok": False, "status": e.code, "why": e.reason}
            except Exception as e:  # noqa: BLE001
                r = {"kind": kind, "ok": False, "why": type(e).__name__}
        r["t"] = int(time.time() * 1000)
        self.push_log.appendleft(r)
        return r

    def test(self) -> list:
        cfg = load_env()
        if not (cfg.get("TESSERA_TG_TOKEN") or cfg.get("TESSERA_WEBHOOK")):
            return [{"ok": False, "why": "no destination configured"}]
        return self._send({"level": "info", "t": int(time.time() * 1000), "text": "Test alert: delivery is working."}, cfg)

    def preload(self) -> None:
        """Restore recent alerts from the database after a restart (not re-pushed)."""
        try:
            rows = db.recent_alerts(200)
        except Exception:  # noqa: BLE001
            return
        with self.lock:
            for r in reversed(rows):
                self.seq += 1
                self.inbox.appendleft({"id": self.seq, **r})

    def report(self, since: int = 0) -> dict:
        with self.lock:
            items = [a for a in self.inbox if a["id"] > since]
        return {"items": items[:200], "last_id": self.seq, "push_log": list(self.push_log)[:10], "config": self.config()}


ALERTS = Alerts()


def start(get_harness, get_engine, every: float = 3.0) -> None:
    ALERTS.preload()

    def loop():
        last_sync = 0.0
        while True:
            try:
                h, eng = get_harness(), get_engine()
                if h is not None:
                    ALERTS.ingest_harness(h)
                if eng is not None:
                    ALERTS.watch_engine(eng)
                if h is not None and time.time() - last_sync > 30:        # durable, queryable trade history
                    lock = getattr(eng, "lock", None)
                    if lock is not None:
                        with lock:
                            trades = list(h.trades)
                    else:
                        trades = list(h.trades)
                    db.sync_trades(trades)
                    last_sync = time.time()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(every)
    threading.Thread(target=loop, daemon=True, name="tessera-alerts").start()
