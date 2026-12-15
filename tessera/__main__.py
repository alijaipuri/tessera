"""Tessera CLI:  python -m tessera <command>"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

DATA, REPORTS = "data", "reports"


def _c(s, code="36"):
    return f"\033[{code}m{s}\033[0m" if sys.stdout.isatty() else s


def cmd_generate(a):
    from .sim import MarketConfig, MarketSimulator
    from .strategy import GLFTMarketMaker, MMParams
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    strat = GLFTMarketMaker(MMParams()) if a.with_mm else None
    sim = MarketSimulator(MarketConfig(seed=a.seed, toxicity=a.toxicity), strategy=strat, record_itch=True)
    t0 = time.perf_counter()
    sim.run_for(a.seconds)
    path = sim.close(a.out)
    bids, asks = sim.book.snapshot()
    with open(a.out + ".book.json", "w") as f:
        json.dump({"symbol": sim.cfg.symbol, "bids": bids, "asks": asks}, f)
    size = os.path.getsize(path)
    print(f"{_c('generated')} {path}: {sim.writer.count:,} ITCH messages, {size/1e6:.1f} MB, "
          f"{a.seconds:,.0f}s of market in {time.perf_counter()-t0:.1f}s wall")


def cmd_replay(a):
    from .itch import ItchReplayer, fmt_ns
    r = ItchReplayer(symbols=[a.symbol] if a.symbol else None).run(a.path, a.max_messages)
    print(f"{_c('replayed')} {r.total_messages:,} msgs in {r.elapsed_s:.2f}s "
          f"= {_c(f'{r.total_messages / r.elapsed_s:,.0f} msgs/s', '1;36')}   last ts {fmt_ns(r.last_ts)}")
    print("message mix:", dict(r.counts.most_common()))
    print(f"trades: {r.trades:,}  volume: {r.volume:,} shares")
    for loc, book in list(r.books.items())[: a.show]:
        if not len(book):
            continue
        bids, asks = book.depth(5)
        print(f"\n  {_c(book.symbol, '1;35')}  {len(book):,} resting orders")
        for (ap, aq, ac) in reversed(asks):
            print(f"      {'':>12}  {ap/1e4:>9.2f}  {_c(f'{aq:>8,}', '35')}  ({ac})")
        for (bp, bq, bc) in bids:
            print(f"      {_c(f'{bq:>8,}', '36')} ({bc:>2})  {bp/1e4:>9.2f}")
    side = a.path + ".book.json"
    if os.path.exists(side) and not a.max_messages:
        ref = json.load(open(side))
        book = r.book_for(ref["symbol"])
        b, s = book.snapshot()
        ok = [list(x) for x in b] == ref["bids"] and [list(x) for x in s] == ref["asks"]
        print("\nverification vs exchange-side book:", _c("EXACT MATCH ✓", "1;32") if ok else _c("MISMATCH ✗", "1;31"))
        if not ok:
            sys.exit(1)


def cmd_bench(a):
    from .bench import run_bench
    rep = run_bench(a.path, a.out)
    f, m = rep["feed"], rep["matching"]
    print(f"{_c('feed handler')}  {f['throughput']['msgs_per_sec']:,.0f} msgs/s")
    for k in ("p50", "p90", "p99", "p99.9", "max"):
        print(f"   {k:>6}: {f['all'][k]/1000:8.2f} µs    matching {m['all'][k]/1000:8.2f} µs")
    print(f"wrote {a.out}/latency.json, latency.png")


def cmd_research(a):
    from .research import run_research
    rep = run_research(a.path, a.out, a.symbol)
    print(f"{_c('alpha research')}  {rep['n_samples']:,} samples @ {rep['sample_ms']}ms, walk-forward {rep['folds']} folds")
    print(f"   {'horizon':>8} {'model':>6} {'R2_oos':>8} {'IC':>7} {'rankIC':>7} {'hit':>6} {'tradeable':>9} {'hit|trd':>8}")
    for h, ms in rep["models"].items():
        for name, s in ms.items():
            print(f"   {h:>8} {name:>6} {s['r2_oos']:8.3f} {s['ic']:7.3f} {s['rank_ic']:7.3f} "
                  f"{s['hit_rate']:6.1%} {s['tradeable_frac']:9.1%} {s['tradeable_hit_rate']:8.1%}")
    print(f"wrote {a.out}/research.json, research.png")


def cmd_backtest(a):
    from .backtest import run_one, run_suite
    from .sim import LatencyConfig, MarketConfig
    from .strategy import MMParams
    if a.suite:
        rep = run_suite(a.out, a.seconds, quick=a.quick)
        h = rep["headline"]["stats"]
        print(f"{_c('headline')} pnl ${h['pnl_total']:,.0f}  sharpe {h['sharpe_annualised']:.1f}  fills {h['fills']:,}")
        print("alpha compare (mean P&L over seeds):",
              {k: round(v["pnl_mean"]) for k, v in rep["alpha_compare"].items()})
        print("latency sweep:", [(r["latency_us"], round(r["pnl_mean"])) for r in rep["latency_sweep"]])
        print("toxicity sweep:", [(r["toxicity"], round(r["none"]), round(r["online"])) for r in rep["toxicity_sweep"]])
        print(f"wrote {a.out}/backtest.json, backtest.png")
        return
    r = run_one(a.seconds, MarketConfig(seed=a.seed, toxicity=a.toxicity),
                MMParams(gamma=a.gamma, alpha_mode=a.alpha),
                LatencyConfig(feed_us=a.latency_us / 2, order_us=a.latency_us / 2))
    s = r["stats"]
    print(f"{_c('backtest')} {a.seconds:,.0f}s sim, {r['events']:,} events in {r['wall_s']:.1f}s wall")
    for k in ("pnl_total", "pnl_spread", "pnl_rebates", "pnl_inventory", "sharpe_annualised",
              "max_drawdown", "fills", "volume", "max_abs_position"):
        v = s[k]
        print(f"   {k:<20} {v:>14,.2f}" if isinstance(v, float) else f"   {k:<20} {v:>14,}")
    print("   markouts (ticks):", {k: round(v, 3) for k, v in s["markouts_ticks"].items()})


def cmd_serve(a):
    import uvicorn
    print(_c(f"Tessera dashboard → http://{a.host}:{a.port}", "1;36"))
    uvicorn.run("tessera.server.app:app", host=a.host, port=a.port, log_level="warning")


def cmd_harness(a):
    from .harness import data as D
    from .harness.store import load_state
    if a.action == "backfill":
        from .firstrun import backfill
        uni = a.symbols.split(",") if a.symbols else D.load_universe()
        print(_c(f"━━ downloading {a.days:.0f} days of 5m bars + funding for {len(uni)} instruments (Bybit public data) ━━", "1;35"))
        t0 = [0.0]

        def dl(i, n, s, bars, fund):
            print(f"   {s:<10} {bars:>6} bars · {fund:>4} funding settlements")
            if i == n:
                print(_c("━━ walk-forward backfill: train → forecast → calibrate → decide → paper trade → score ━━", "1;35"))
                t0[0] = time.perf_counter()

        def prog(h, t, n):
            champ = h.evo.champion["id"] if h.evo else "-"
            print(f"\r   {t / n:6.1%}  bars {t:,}/{n:,}  trades {len(h.trades)}  validated "
                  f"{sum(h.validated.values())}/{len(h.syms)}  EVO champion {champ}", end="", flush=True)
        h, rows = backfill(a.days, uni, mode=a.mode, primary=a.primary, evolution=not a.no_evolution, on_download=dl, on_progress=prog)
        print(f"\n   done in {time.perf_counter() - t0[0]:.0f}s")
        print(f"   saved state + {rows:,} forecast rows to data/harness/")
        h_ = h
    else:
        h_ = load_state()
        if h_ is None:
            print("no harness state yet: run  python -m tessera harness backfill")
            return
    from .harness.report import eval_report, trades_report
    for m in h_.cfg.models:
        ev = eval_report(h_, m)["questions"]
        print(_c(f"\n{m.upper()}  skill vs base rates (independent windows, 90% CI)", "1;36"))
        for q, r in ev.items():
            if r.get("n", 0) < 10:
                continue
            lo, hi = r["skill_ci"]
            print(f"   {r['label']:<20} n={r['n']:<6} skill {r['skill_base']:+.4f}  [{lo:+.4f}, {hi:+.4f}]  "
                  f"w={r['weight']:.2f}" + (f"  AUC {r['auc']:.3f}  ECE {r['ece_cal']:.3f}" if r.get('auc') else ""))
    st = trades_report(h_)["stats"]
    print(_c(f"\nTRADES ({h_.cfg.mode})", "1;36"), {k: st[k] for k in ("trades", "net_pnl", "win_rate", "avg_r", "return_pct")})
    print("validated:", [s for s, v in h_.validated.items() if v])


def cmd_demo(a):
    itch = os.path.join(DATA, "session.itch")
    print(_c("━━ 1/4 generate a market session as NASDAQ ITCH 5.0 ━━", "1;35"))
    cmd_generate(argparse.Namespace(out=itch, seconds=a.seconds, seed=7, toxicity=1.0, with_mm=True))
    print(_c("━━ 2/4 feed handler: replay + verify book reconstruction ━━", "1;35"))
    cmd_replay(argparse.Namespace(path=itch, symbol=None, max_messages=None, show=1))
    print(_c("━━ 3/4 latency lab ━━", "1;35"))
    cmd_bench(argparse.Namespace(path=itch, out=REPORTS))
    print(_c("━━ 4/4 alpha research + backtest suite ━━", "1;35"))
    cmd_research(argparse.Namespace(path=itch, out=REPORTS, symbol=None))
    cmd_backtest(argparse.Namespace(suite=True, out=REPORTS, seconds=a.seconds, quick=a.quick))
    print(_c("\nall done → python -m tessera serve", "1;36"))


def cmd_user(a):
    """Manage accounts from the server's shell (works before anyone can sign in)."""
    import getpass

    from . import auth as A
    if a.action == "list":
        for u in A.list_users():
            print(f"{u['id']:>3}  {u['username']:<20} {u['role']:<7} {'disabled' if u['disabled'] else 'active'}")
        return
    if a.action == "invite":
        print(A.create_invite(None, a.role, a.days))
        print(f"(one sign-up as {a.role}, valid {a.days} days; shown once)")
        return
    if not a.name:
        sys.exit("usage: python -m tessera user add|passwd <name>")
    pw = os.environ.get("TESSERA_PASSWORD") or getpass.getpass(f"password for {a.name}: ")
    if not os.environ.get("TESSERA_PASSWORD") and getpass.getpass("again: ") != pw:
        sys.exit("passwords differ")
    try:
        if a.action == "add":
            uid = A.create_user(a.name, pw, a.role)
            print(f"created {a.role} '{a.name}' (id {uid})")
        else:
            u = next((x for x in A.list_users() if x["username"].lower() == a.name.lower()), None)
            if u is None:
                sys.exit("no such user")
            A.set_password(u["id"], pw)
            print("password changed; existing sessions signed out")
    except ValueError as e:
        sys.exit(str(e))


def cmd_site(a):
    from .site import export
    snap = export(a.out)
    print(f"wrote {a.out}: {len(snap['symbols'])} symbols, {snap['trades']['stats']['trades']} trades, "
          f"ledger {snap['ledger']['blocks']} blocks ({os.path.getsize(a.out) / 1024:.0f} KB)")


def main(argv=None):
    p = argparse.ArgumentParser(prog="tessera", description="Tessera: research trading terminal and exchange simulator")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="simulate a session and record it as ITCH 5.0")
    g.add_argument("--out", default=os.path.join(DATA, "session.itch"))
    g.add_argument("--seconds", type=float, default=1800)
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--toxicity", type=float, default=1.0)
    g.add_argument("--with-mm", action="store_true", help="include the market maker's own orders")
    g.set_defaults(fn=cmd_generate)

    r = sub.add_parser("replay", help="feed handler: rebuild books from an ITCH file (.gz ok)")
    r.add_argument("path")
    r.add_argument("--symbol")
    r.add_argument("--max-messages", type=int)
    r.add_argument("--show", type=int, default=3)
    r.set_defaults(fn=cmd_replay)

    b = sub.add_parser("bench", help="latency lab")
    b.add_argument("path")
    b.add_argument("--out", default=REPORTS)
    b.set_defaults(fn=cmd_bench)

    rs = sub.add_parser("research", help="short-horizon alpha research")
    rs.add_argument("path")
    rs.add_argument("--symbol")
    rs.add_argument("--out", default=REPORTS)
    rs.set_defaults(fn=cmd_research)

    bt = sub.add_parser("backtest", help="market-making backtest")
    bt.add_argument("--seconds", type=float, default=1800)
    bt.add_argument("--seed", type=int, default=7)
    bt.add_argument("--gamma", type=float, default=0.5)
    bt.add_argument("--alpha", default="online", choices=["none", "microprice", "online"])
    bt.add_argument("--toxicity", type=float, default=1.0)
    bt.add_argument("--latency-us", type=float, default=50)
    bt.add_argument("--suite", action="store_true", help="alpha compare + latency & toxicity sweeps")
    bt.add_argument("--quick", action="store_true")
    bt.add_argument("--out", default=REPORTS)
    bt.set_defaults(fn=cmd_backtest)

    s = sub.add_parser("serve", help="live dashboard")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)

    hz = sub.add_parser("harness", help="forecast harness on live Bybit data (paper only)")
    hz.add_argument("action", choices=["backfill", "status"])
    hz.add_argument("--days", type=float, default=35)
    hz.add_argument("--mode", default="strict", choices=["strict", "explore"])
    hz.add_argument("--primary", default="evo", choices=["logit", "gbm", "ens", "evo"])
    hz.add_argument("--symbols", default="", help="comma-separated Bybit USDT perps (default: saved universe)")
    hz.add_argument("--no-evolution", action="store_true", help="disable the champion/challenger loop")
    hz.set_defaults(fn=cmd_harness)

    us = sub.add_parser("user", help="accounts: add, passwd, list, invite")
    us.add_argument("action", choices=["add", "passwd", "list", "invite"])
    us.add_argument("name", nargs="?")
    us.add_argument("--role", default="member", choices=["admin", "member"])
    us.add_argument("--days", type=int, default=7, help="invite validity")
    us.set_defaults(fn=cmd_user)

    st = sub.add_parser("site", help="export the public research snapshot for the website (docs/data/)")
    st.add_argument("--out", default="docs/data/snapshot.json")
    st.set_defaults(fn=cmd_site)
    ap_ = sub.add_parser("app", help="open the desktop app (needs: pip install pywebview)")
    ap_.add_argument("--selftest", action="store_true", help="start the engine headless, check it, exit")
    ap_.set_defaults(fn=lambda a: sys.exit(__import__("tessera.desktop", fromlist=["main"]).main(["--selftest"] if a.selftest else [])))

    d = sub.add_parser("demo", help="run the whole pipeline end to end")
    d.add_argument("--seconds", type=float, default=1800)
    d.add_argument("--quick", action="store_true")
    d.set_defaults(fn=cmd_demo)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
