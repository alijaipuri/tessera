"""Export a public, read-only snapshot of the harness for the project website (docs/data/snapshot.json).

Everything on the site that isn't live market data comes from this file, which comes from the saved harness
state, so the website never shows a number the terminal didn't produce. It contains no account data, keys,
order history from a venue, or anything from data/.env.
"""
from __future__ import annotations

import json
import os
import time

from .harness import report as R
from .harness.ledger import Ledger
from .harness.store import load_state

OUT = "docs/data/snapshot.json"
MODELS = ("logit", "gbm", "ens", "evo")


def _q(qr: dict) -> dict:
    keep = ("n", "label", "skill_base", "skill_ci", "auc", "auc_base", "ece_cal", "base_rate", "weight", "verdict", "rel_cal")
    return {k: qr.get(k) for k in keep}


def export(path: str = OUT) -> dict:
    h = load_state()
    if h is None:
        raise SystemExit("no harness state: run `python -m tessera harness backfill` first")
    models = {}
    for m in MODELS:
        if m in h.cfg.models:
            e = R.eval_report(h, m)
            models[m] = {q: _q(v) for q, v in e["questions"].items()}
    v = R.valid_report(h)
    t = R.trades_report(h)
    ev = R.evolution_report(h)
    lg = Ledger().status()
    snap = {
        "generated": int(time.time() * 1000),
        "window": {"from": int(h.ts[h.cfg.warmup_days * 288]), "to": int(h.ts[-1]), "bars": int(len(h.ts))},
        "symbols": list(h.syms),
        "classes": getattr(h, "classes", {}) if isinstance(getattr(h, "classes", {}), dict) else {},
        "primary": h.cfg.primary,
        "models": models,
        "validation": [{k: s.get(k) for k in ("symbol", "n", "skill", "lo", "hi", "validated")} for s in v["symbols"]],
        "drift": {"alarm": v["drift"]["alarm"], "lambda": v["drift"]["lambda"]},
        "trades": {"stats": t["stats"], "equity": t["equity"][::4] + t["equity"][-1:],
                   "list": [{k: x.get(k) for k in ("symbol", "side", "t_entry", "t_exit", "entry", "exit", "pnl", "r", "reason", "mode")}
                            for x in t["trades"]]},
        "evolution": {"champion": ev["champion"], "tested": ev["tested"], "alpha": ev["alpha"],
                      "lineage": ev["lineage"][-40:]},
        "ledger": {"blocks": lg["blocks"], "head": lg["head"], "first_t": lg["first_t"], "last_t": lg["last_t"]},
    }
    snap = R._clean(snap)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(snap, f, separators=(",", ":"))
    return snap
