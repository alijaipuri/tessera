/* Tessera terminal: desk screens (models, news & flow, microstructure, alpha, execution, lab, arena,
   academy), the command line, F-keys and dialogs. Uses the chart kit in charts.js. */
"use strict";
const post = (p, body) => fetch("/api/x/" + p, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
  .then(async (r) => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || r.status); return j; });
const f2 = (v, d = 2) => (v == null || !isFinite(v) ? "—" : (+v).toFixed(d));
const bp = (v, d = 1) => (v == null || !isFinite(v) ? "—" : (+v).toFixed(d) + "bp");
const ago = (ms) => { const s = (Date.now() - ms) / 1000; return s < 60 ? s.toFixed(0) + "s" : s < 3600 ? (s / 60).toFixed(0) + "m" : (s / 3600).toFixed(1) + "h"; };
const VCOL = { binance: COL.logit, okx: COL.gbm, binance_spot: COL.base, coinbase: COL.t2, bybit: COL.text };
const VLBL = { bybit: "Bybit perp", binance: "Binance perp", binance_spot: "Binance spot", okx: "OKX perp", coinbase: "Coinbase spot" };
const coinSeg = (id, cur) => `<div class="seg" id="${id}">${["BTC", "ETH", "SOL"].map((c) => `<button data-c="${c}" class="${c === cur ? "on" : ""}">${c}</button>`).join("")}</div>`;
const wireSeg = (id, fn) => document.querySelectorAll(`#${id} button`).forEach((b) => (b.onclick = () => fn(b.dataset.c || b.dataset.v)));
const timers = {};
function every(name, ms, fn) { clearInterval(timers[name]); timers[name] = setInterval(() => (S.screen === name ? fn() : clearInterval(timers[name])), ms); }
window.SCREENS = {};
const P = { microCoin: "BTC", alphaCoin: "BTC", alphaH: "5", lab: null, labForm: { symbol: "BTCUSDT", interval: "60", days: 365, family: "momentum", fee_bps: 5.5 }, sor: { coin: "BTC", side: 1, usd: 1000000 }, ac: { coin: "BTC", usd: 5000000, minutes: 30 } };

// ================================================================ MODELS: self-improvement loop
SCREENS.models = async function () {
  const el = $("scr-models");
  let e; try { e = await apx("evolution"); } catch (err) { el.innerHTML = `<div class="banner">${err.message}</div>`; return; }
  if (!e.enabled) { el.innerHTML = `<div class="banner">Evolution is disabled for this harness (built with --no-evolution).</div>`; return; }
  const promos = e.lineage.filter((x) => x.event === "promote"), retired = e.lineage.filter((x) => x.event === "retire");
  const ids = Object.keys(e.curves), days = [...new Set(ids.flatMap((k) => e.curves[k].map((p) => p[0])))].sort((a, b) => a - b);
  const champ = e.champion.id, series = {};
  for (const k of ids) { const m = new Map(e.curves[k]); series[k] = days.map((d) => (m.has(d) ? m.get(d) : null)); }
  const imp = e.importance[e.importance.length - 1];
  el.innerHTML = `<div class="bar"><h1>Models · self-improvement</h1><span class="pill">champion ${champ}</span><span class="dim">${e.champion.label}</span></div>
    <p class="lead">The EVO slot is a <b>champion / challenger</b> loop. Each day it mutates the champion (hyper-parameters, feature groups, model family, training window) into challengers, runs them <b>in shadow on the same live bars</b>, and compares total log-loss over all six questions on independent windows since each challenger was born. A challenger is <b>promoted</b> only when the paired bootstrap interval of its improvement sits above zero at a <b>Bonferroni-corrected</b> level (α = ${e.alpha} split over every challenger ever tested), so the more ideas it tries, the stronger the proof it needs. Worse ones are retired. Nothing is promoted on in-sample fit.</p>
    <div class="grid">
      ${kpi("c3", "Challengers tested", e.tested, `${promos.length} promoted · ${retired.length} retired`)}
      ${kpi("c3", "Live challengers", e.challengers.length, e.challengers.map((c) => c.id + " · " + c.change).join("<br>") || "next spawn at the daily check")}
      ${kpi("c3", "Promotion test", "paired bootstrap", `n ≥ ${e.min_windows} windows · budget ${e.budget} windows · Bonferroni`)}
      ${kpi("c3", "Current champion", champ, e.champion.change ? "from " + e.champion.parent + ": " + e.champion.change : "seed model")}
      ${card("c8", `Daily log-loss per model (lower is better) ${leg([[COL.logit, "champion " + champ, "ln"], [COL.base, "every other model", "ln"]])}`, `<div class="ch" style="height:300px"><canvas id="moC"></canvas></div><div class="note">Mean log-loss per forecast across all questions, each model on its own live forecasts. Gaps = model not alive that day.</div>`)}
      ${card("c4", `What the champion uses · permutation importance`, `<div class="ch" style="height:300px"><canvas id="moI"></canvas></div><div class="note">Log-loss increase when a feature group is shuffled (recent bars). ${imp ? "Model " + imp.model + " · " + utc(imp.t, true) : ""}</div>`)}
      ${card("c12", "Lineage", `<div class="lin" style="max-height:360px;overflow:auto">${e.lineage.slice().reverse().map((x) => `<div class="${x.event}">${x.t_ms ? utc(x.t_ms, true) : "start      "} · <b>${x.event.toUpperCase().padEnd(7, " ")}</b> ${x.id} ${x.change ? "· " + x.change : ""} ${x.n ? `· Δ log-loss/window ${sgn(x.mean, 4)} [${sgn(x.lo, 4)}, ${sgn(x.hi, 4)}] n=${x.n} q=${f2(x.q, 4)}` : ""} ${x.why ? "· " + x.why : ""} <span class="dim">${x.label}</span></div>`).join("")}</div>`)}
    </div>`;
  new Line($("moC"), { series: ids.map((k) => ({ key: k, label: k, color: k === champ ? COL.logit : rgba(COL.base, 0.55) })), yFmt: (v) => v.toFixed(3), xFmt: (t) => new Date(t).toISOString().slice(5, 10), tipX: (t) => new Date(t).toISOString().slice(0, 10) })
    .set(days, series);
  if (imp) new Bars($("moI"), { horizontal: true, fmt: (v) => v.toFixed(3), name: "Δ log-loss", color: () => COL.logit, p: { l: 90, r: 12, t: 6, b: 24 } })
    .set(Object.entries(imp.groups).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: k, v })));
};

// ================================================================ NEWS & FLOW
SCREENS.news = async function () {
  const el = $("scr-news");
  const sym = S.state?.universe?.includes(S.sym) ? S.sym : "BTCUSDT";
  const [n, d, l, b] = await Promise.all([apx("news"), apx("derivs?symbol=" + sym).catch(() => null), apx("liqs").catch(() => ({ rows: [] })), apx("blocks").catch(() => ({ rows: [] }))]);
  const fg = n.fear_greed || [], last = fg[fg.length - 1];
  el.innerHTML = `<div class="bar"><h1>News &amp; flow</h1><span class="pill">${short(sym)}</span><span class="dim">headlines refresh every 2 min · tapes live</span></div>
    <p class="lead">Headlines from CoinDesk, Cointelegraph and Decrypt, scored with a transparent finance lexicon and then <b>labelled by the market</b>: BTC's return over the 15 minutes after publication. The information coefficient says whether headline sentiment has predicted anything, with a bootstrap interval. Derivatives positioning, the liquidation tape and block trades come from live exchange streams.</p>
    <div class="grid">
      ${kpi("c3", "Fear & Greed", last ? last.value : "—", last ? last.label + " · alternative.me" : "")}
      ${kpi("c3", "Sentiment → 15m return IC", n.ic != null ? f2(n.ic, 3) : "—", n.ic_ci ? `90% CI [${f2(n.ic_ci[0], 3)}, ${f2(n.ic_ci[1], 3)}] · n=${n.n_labelled}` : `${n.n_labelled || 0} labelled so far (need 15)`)}
      ${kpi("c3", "After positive / negative", n.lean ? `${bp(n.lean.positive_ret_bps)} / ${bp(n.lean.negative_ret_bps)}` : "—", "mean BTC move 15m after the headline")}
      ${kpi("c3", "Funding now", d?.live?.fundingRate != null ? f2(d.live.fundingRate * 1e4, 2) + "bp" : d?.funding?.length ? f2(d.funding[d.funding.length - 1][1] * 1e4, 2) + "bp" : "—", "per settlement · longs pay when positive")}
      ${card("c6", "Fear &amp; Greed index · 60 days", `<div class="ch"><canvas id="nwF"></canvas></div>`)}
      ${card("c6", `Funding rate history · ${short(sym)}`, `<div class="ch"><canvas id="nwR"></canvas></div>`)}
      ${card("c6", "Open interest", `<div class="ch"><canvas id="nwO"></canvas></div>`)}
      ${card("c6", "Long / short account ratio", `<div class="ch"><canvas id="nwL"></canvas></div>`)}
      ${card("c7", "Headlines", `<div style="max-height:440px;overflow:auto"><table class="data"><tr><th class="l">Time</th><th class="l">Source</th><th class="l">Headline</th><th>Sent.</th><th>BTC +15m</th></tr>${n.headlines.slice(0, 80).map((h) => `<tr><td class="l">${utc(h.t, true)}</td><td class="l dim">${h.source}</td><td class="l" style="white-space:normal;max-width:480px"><a href="${h.link}" target="_blank" rel="noopener">${h.title}</a> ${h.tags.map((t) => `<span class="tagx">${t}</span>`).join(" ")}</td><td class="${h.sentiment > 0 ? "up" : h.sentiment < 0 ? "down" : ""}">${f2(h.sentiment, 2)}</td><td class="${(h.ret15 || 0) >= 0 ? "up" : "down"}">${h.ret15 != null ? bp(h.ret15) : "…"}</td></tr>`).join("")}</table></div>`)}
      ${card("c5", "Liquidations · live (all universe)", `<div style="max-height:210px;overflow:auto"><table class="data"><tr><th class="l">Time</th><th class="l">Symbol</th><th class="l">Liquidated</th><th>Price</th><th>Notional</th></tr>${l.rows.slice(0, 40).map((x) => `<tr><td class="l">${utc(x.t, true)}</td><td class="l">${short(x.symbol)}</td><td class="l ${x.side === "long" ? "down" : "up"}">${x.side}</td><td>${fmtPx(x.price)}</td><td>$${fmtBig(x.notional)}</td></tr>`).join("") || `<tr><td class="l dim" colspan="5">No liquidations since the stream connected.</td></tr>`}</table></div>
        <h3 style="margin-top:12px">Block trades · BTC ≥ $250k, ETH ≥ $150k, SOL ≥ $75k</h3><div style="max-height:200px;overflow:auto"><table class="data"><tr><th class="l">Time</th><th class="l">Venue</th><th class="l">Coin</th><th class="l">Side</th><th>Price</th><th>Notional</th></tr>${b.rows.slice(0, 40).map((x) => `<tr><td class="l">${new Date(x.t).toISOString().slice(11, 23)}</td><td class="l">${VLBL[x.venue] || x.venue}</td><td class="l">${x.coin}</td><td class="l ${x.side > 0 ? "up" : "down"}">${x.side > 0 ? "BUY" : "SELL"}</td><td>${fmtPx(x.px)}</td><td>$${fmtBig(x.usd)}</td></tr>`).join("") || `<tr><td class="l dim" colspan="6">No block prints yet.</td></tr>`}</table></div>`)}
    </div>`;
  const ts = (a) => a.map((x) => x[0]);
  new Bars($("nwF"), { fmt: (v) => v.toFixed(0), name: "Fear & Greed", labelEvery: 10, color: (v) => (v >= 50 ? COL.up : COL.down), refs: [{ v: 50, color: COL.t3 }] }).set(fg.map((x) => ({ label: new Date(x.t).toISOString().slice(5, 10), v: x.value, tip: new Date(x.t).toISOString().slice(0, 10) + " · " + x.label })));
  if (d?.funding?.length) new Bars($("nwR"), { fmt: (v) => v.toFixed(2) + "bp", name: "funding", labelEvery: Math.ceil(d.funding.length / 10) }).set(d.funding.map((x) => ({ label: new Date(x[0]).toISOString().slice(5, 10), v: x[1] * 1e4, tip: utc(x[0], true) })));
  const line = (id, a, lbl, fmt) => a && a.length ? new Line($(id), { series: [{ key: "v", label: lbl, color: COL.logit, area: true }], yFmt: fmt, xFmt: (t) => new Date(t).toISOString().slice(5, 10), tipX: (t) => utc(t, true) }).set(ts(a), { v: a.map((x) => x[1]) }) : ($(id).parentElement.innerHTML = `<div class="empty">Not available for ${short(sym)}.</div>`);
  line("nwO", d?.oi, "open interest (contracts)", (v) => fmtBig(v)); line("nwL", d?.ls_ratio, "accounts long ÷ short", (v) => v.toFixed(2));
  every("news", 30000, SCREENS.news);
};

// ================================================================ MICRO: multi-venue microstructure
SCREENS.micro = async function () {
  const el = $("scr-micro"), c = P.microCoin;
  let st, bk, fl, ll, vn;
  try { [st, bk, fl, ll, vn] = await Promise.all([apx("micro/status"), apx("micro/book?coin=" + c), apx("micro/flow?coin=" + c), apx("micro/leadlag?coin=" + c), apx("micro/venues?coin=" + c)]); }
  catch (err) { el.innerHTML = `<div class="banner">Microstructure engine: ${err.message}</div>`; return; }
  const F = st.feeds, hk = fl.hawkes || {}, lv = ll.venues || {};
  const leaders = Object.entries(lv).filter(([, v]) => v.leader).map(([k, v]) => v.peak_lag_ms === 0 ? `${VLBL[k]}: in sync with Bybit at 20ms resolution` : `${VLBL[k]}: ${v.leader === "bybit" ? "Bybit leads" : VLBL[v.leader] + " leads"} by ${Math.abs(v.peak_lag_ms)}ms (LLR ${f2(v.llr, 1)})`);
  el.innerHTML = `<div class="bar"><h1>Microstructure</h1>${coinSeg("miC", c)}<span class="dim">5 venues · websocket · tick engine p50 ${f2(st.tick_ms_p50, 1)}ms / p99 ${f2(st.tick_ms_p99, 1)}ms · up ${(st.uptime_s / 60).toFixed(0)}m</span></div>
    <p class="lead">Live order books and trades from <b>Bybit, Binance (perp + spot), OKX and Coinbase</b>, timestamped on arrival and corrected for each venue's clock offset (NTP-style, lowest-RTT sample). From them: the consolidated best bid/offer, cross-venue <b>lead-lag</b> (who moves first, in exchange time), multi-level <b>order-flow imbalance</b>, a learned <b>queue model</b> (P(next mid move up | book imbalance)), Kyle's λ, VPIN, and a self-exciting <b>Hawkes</b> fit of trade arrivals.</p>
    <div class="grid">
      ${card("c7", "Feed health · latency (exchange → this machine, clock-corrected)", `<table class="data"><tr><th class="l">Venue</th><th class="l">Status</th><th>Msgs/s</th><th>Latency p50</th><th>p90</th><th>p99</th><th>Raw p50</th><th>Clock ±</th><th>Reconnects</th></tr>${Object.entries(F).map(([k, f]) => `<tr><td class="l"><b>${f.label}</b></td><td class="l ${f.connected ? "up" : "down"}">${f.connected ? "● live" : "○ down"} <span class="dim">${f.last_msg_age_ms != null ? f2(f.last_msg_age_ms, 0) + "ms" : ""}</span></td><td>${f2(f.rate, 0)}</td><td>${f.lat_p50 != null ? f2(f.lat_p50, 0) + "ms" : "—"}</td><td>${f.lat_p90 != null ? f2(f.lat_p90, 0) + "ms" : "—"}</td><td>${f.lat_p99 != null ? f2(f.lat_p99, 0) + "ms" : "—"}</td><td>${f.raw_p50 != null ? f2(f.raw_p50, 0) + "ms" : "—"}</td><td>${f.clock_unc_ms != null ? f2(f.clock_unc_ms, 0) + "ms" : "unsynced"}</td><td>${Math.max(0, f.connects - 1)}</td></tr>`).join("")}</table><div class="note">Raw = receive time − exchange timestamp with no clock correction. Venues whose REST clock is unreachable stay unsynced and are shown raw only.</div>`)}
      ${card("c5", `Consolidated BBO · ${c}`, `<table class="data"><tr><th class="l">Venue</th><th>Bid</th><th>Ask</th><th>Spread</th><th>vs Bybit</th><th>Age</th></tr>${vn.rows.map((r) => `<tr><td class="l">${VLBL[r.venue]}${r.quote !== "USDT" ? ` <span class="tagx">${r.quote}</span>` : ""}</td><td class="up">${fmtPx(r.bid)}</td><td class="down">${fmtPx(r.ask)}</td><td>${bp(r.spread_bps, 2)}</td><td>${bp(r.vs_bybit_bps, 2)}</td><td>${f2(r.age_ms, 0)}ms</td></tr>`).join("")}</table>
        ${vn.consolidated ? `<div class="note">Best bid <b>${fmtPx(vn.consolidated.bid)}</b> (${VLBL[vn.consolidated.bid_venue]}) · best ask <b>${fmtPx(vn.consolidated.ask)}</b> (${VLBL[vn.consolidated.ask_venue]}) · consolidated spread <b>${bp(vn.consolidated.spread_bps, 2)}</b>${vn.consolidated.spread_bps < 0 ? " (locked/crossed across venues)" : ""}. Perps only.</div>` : ""}
        <div class="note">Cross-venue crosses in the last hour: <b>${ll.crosses?.n_1h ?? 0}</b>, max gross ${bp(ll.crosses?.max_gross_bps, 2)}, profitable after taker fees: <b>${ll.crosses?.n_net_positive ?? 0}</b>.</div>`)}
      ${card("c7", `Lead-lag · cross-correlation of 20ms mid returns vs Bybit ${leg(Object.keys(lv).map((k) => [VCOL[k], VLBL[k], k.includes("spot") || k === "coinbase" ? "dash" : "ln"]))}`, `<div class="ch" style="height:260px"><canvas id="miL"></canvas></div><div class="note">Peak at a <b>negative</b> lag = that venue moves <b>before</b> Bybit. ${leaders.join(" · ") || "Collecting data…"}. Feed latency differences are removed in the exchange-time numbers below.</div>
        <table class="data" style="margin-top:6px"><tr><th class="l">Venue</th><th>Peak lag (arrival)</th><th>Lead in exchange time</th><th>Peak ρ</th><th>LLR</th><th>Basis now</th><th>Basis mean ± sd</th></tr>${Object.entries(lv).map(([k, v]) => `<tr><td class="l">${VLBL[k]}</td><td>${v.peak_lag_ms}ms</td><td>${v.lead_ms_exchange_time != null ? f2(v.lead_ms_exchange_time, 0) + "ms" : "—"}</td><td>${f2(v.peak_cc, 3)}</td><td>${f2(v.llr, 1)}</td><td>${bp(v.basis_bps_now, 2)}</td><td>${bp(v.basis_bps_mean, 2)} ± ${f2(v.basis_bps_std, 2)}</td></tr>`).join("")}</table>`)}
      ${card("c5", "Queue model · P(next mid move is up | L1 imbalance)", `<div class="ch" style="height:230px"><canvas id="miQ"></canvas></div><div class="note">Learned online from Bybit's book. A well-calibrated microprice: imbalance −1 (all size on the ask) → the next move is usually down. Microprice now <b>${fmtPx(bk.micro)}</b> vs mid ${fmtPx(bk.mid)} · imbalance L1 ${f2(bk.imb1, 2)} / L5 ${f2(bk.imb5, 2)}.</div>`)}
      ${kpi("c3", "Kyle's λ (price impact)", fl.kyle_lambda_bps_per_musd != null ? f2(fl.kyle_lambda_bps_per_musd, 2) + " bp/$M" : "—", `R² ${f2(fl.kyle_r2, 3)} · 1s mid change on signed flow`)}
      ${kpi("c3", "VPIN (flow toxicity)", f2(fl.vpin, 2), "volume-bucketed order imbalance · 0.5 is high")}
      ${kpi("c3", "Hawkes branching ratio", hk.buy ? `${f2(hk.buy.n, 2)} / ${f2(hk.sell?.n, 2)}` : "—", hk.buy ? `buys / sells · half-life ${f2(hk.buy.half_life_s * 1000, 1)}ms · LR ${f2(hk.buy.lr_stat, 0)}` : "fitting every 60s")}
      ${kpi("c3", "Realised vol (1s)", fl.rv_1s_bps != null ? bp(fl.rv_1s_bps, 2) : "—", fl.rv_annual != null ? `${pct(fl.rv_annual, 0)} annualised` : "")}
      ${card("c6", "Trade markouts by size · mid move after the print, in the aggressor's favour", `<div class="ch" style="height:220px"><canvas id="miM"></canvas></div><div class="note">Positive = the aggressor was informed (the price kept going their way). Bars = 5s horizon.</div>`)}
      ${card("c6", `Book walls · ${c} (≥ 3× mean and ≥ 10× median level, ≥ $100k)`, `<table class="data"><tr><th class="l">Side</th><th>Price</th><th>Distance</th><th>Size</th><th>× mean</th><th>Age</th></tr>${(bk.walls || []).map((w) => `<tr><td class="l ${w.side === "bid" ? "up" : "down"}">${w.side}</td><td>${fmtPx(w.price)}</td><td>${bp(w.dist_bps, 1)}</td><td>$${fmtBig(w.usd)}</td><td>${f2(w.x_mean, 1)}×</td><td>${f2(w.age_s, 0)}s</td></tr>`).join("") || `<tr><td class="l dim" colspan="6">No walls in the top 50 levels right now.</td></tr>`}</table>`)}
    </div>`;
  wireSeg("miC", (x) => { P.microCoin = x; SCREENS.micro(); });
  if (ll.ready) { const ks = Object.keys(lv); new Line($("miL"), { series: ks.map((k) => ({ key: k, label: VLBL[k], color: VCOL[k], dash: k.includes("spot") || k === "coinbase" })), yFmt: (v) => v.toFixed(2), xFmt: (v) => v + "ms", tipX: (v) => "lag " + v + "ms", refs: [{ v: 0, color: COL.t3 }] }).set(ll.lags_ms, Object.fromEntries(ks.map((k) => [k, lv[k].cc]))); }
  new Bars($("miQ"), { fmt: (v) => (v * 100).toFixed(0) + "%", name: "P(up)", color: (v) => (v >= 0.5 ? COL.up : COL.down), refs: [{ v: 0.5, color: COL.t3 }] }).set((bk.queue_model || []).map((q) => ({ label: f2((q.lo + q.hi) / 2, 1), v: q.p_up, n: q.n, tip: `imbalance ${f2(q.lo, 1)}…${f2(q.hi, 1)} · next Δmid ${bp(q.dmid_bps, 2)}` })));
  const m5 = (fl.markouts?.by_h || []).find((x) => x.h === 5);
  if (m5) new Bars($("miM"), { fmt: (v) => v.toFixed(2) + "bp", name: "5s markout" }).set(m5.rows.map((r, i) => ({ label: fl.markouts.labels[i], v: r.bps, n: r.n })));
  every("micro", 3000, SCREENS.micro);
};

// ================================================================ ALPHA: tick alpha + shadow market maker
SCREENS.alpha = async function () {
  const el = $("scr-alpha"), c = P.alphaCoin;
  let a, sh; try { [a, sh] = await Promise.all([apx("micro/alpha?coin=" + c), apx("micro/shadow")]); } catch (err) { el.innerHTML = `<div class="banner">${err.message}</div>`; return; }
  const H = a.horizons.map(String), h = a.by_h[P.alphaH] || a.by_h[H[0]], tr = a.trade || {};
  const coefs = Object.entries(h.coef_all || {}).sort((x, y) => Math.abs(y[1]) - Math.abs(x[1])).slice(0, 12);
  el.innerHTML = `<div class="bar"><h1>Tick alpha</h1>${coinSeg("alC", c)}<span class="dim">${a.steps.toLocaleString()} steps of 100ms · prequential (predict, then learn)</span></div>
    <p class="lead">A self-updating short-horizon return model. <b>8 experts</b> (book / flow / cross-venue / all features × fast and slow memory) are recursive least squares regressions, updated every 100ms <b>after</b> their prediction is scored. A <b>fixed-share exponential-weights</b> ensemble shifts weight to whichever expert is working now and can switch back when the regime changes. Information coefficient (IC) is measured on non-overlapping windows with a bootstrap interval, and tradability is net of taker fees.</p>
    <div class="grid">
      ${card("c6", `IC by horizon · ensemble, with 90% CI ${leg([[COL.up, "IC > 0"], [COL.down, "IC < 0"]])}`, `<div class="ch" style="height:240px"><canvas id="alIC"></canvas></div><div class="note">IC = correlation of predicted and realised return on independent windows. The decay across horizons is the signal's half-life.</div>`)}
      ${card("c6", `Expert weights · ${P.alphaH}s horizon · leader <b>${h.leader}</b>`, `<div class="seg" id="alH" style="margin-bottom:8px">${H.map((x) => `<button data-v="${x}" class="${x === P.alphaH ? "on" : ""}">${x}s</button>`).join("")}</div><div class="ch" style="height:200px"><canvas id="alW"></canvas></div>`)}
      ${kpi("c3", `IC · ${P.alphaH}s`, f2(h.ic, 3), `90% CI [${f2(h.ic_lo, 3)}, ${f2(h.ic_hi, 3)}] · n=${h.n_indep}`)}
      ${kpi("c3", "Out-of-sample R²", pct(h.r2_oos, 2), `hit rate ${pct(h.hit_rate, 1)} · σ(y) ${bp(h.y_std_bps, 2)}`)}
      ${kpi("c3", "Prediction now", bp(h.pred_now, 2), `${P.alphaH}s ahead · ${c}`)}
      ${kpi("c3", "Tradable after fees?", ["5", "30", "60"].map((k) => (tr[k]?.avg_net_bps != null ? `${k}s ${sgn(tr[k].avg_net_bps, 1)}` : "")).filter(Boolean).join(" · ") || "—", "avg net bp per signal when |pred| > cost")}
      ${card("c6", `Ensemble coefficients · ${P.alphaH}s (standardised features, top 12)`, `<div class="ch" style="height:300px"><canvas id="alK"></canvas></div>`)}
      ${card("c6", "Shadow market maker · GLFT quotes on Bybit SOL, simulated against the real book", `
        <div class="kgrid"><div><div class="k">P&amp;L</div><div class="v ${sh.pnl >= 0 ? "up" : "down"}">${usd(sh.pnl)}</div><div class="s">${bp(sh.pnl_bps_volume, 2)} of volume · ${sh.fills} fills</div></div>
          <div><div class="k">Spread · inventory · fees</div><div class="v">${usd(sh.spread_pnl)} · ${usd(sh.inventory_pnl)}</div><div class="s">fees ${usd(-sh.fees)} (maker ${sh.params.maker_fee_bps}bp)</div></div>
          <div><div class="k">Markouts 1s / 5s / 30s</div><div class="v">${[sh.markout_1s, sh.markout_5s, sh.markout_30s].map((x) => sgn(x, 1)).join(" / ")}bp</div><div class="s">negative = adverse selection</div></div>
          <div><div class="k">Inventory</div><div class="v">${usd(sh.inventory_usd, 0)}</div><div class="s">${f2(sh.inventory, 2)} ${sh.coin}</div></div>
          <div><div class="k">Fill model</div><div class="v">A ${f2(sh.A, 2)} · κ ${f2(sh.kappa, 3)}</div><div class="s">λ(δ) = A·e^(−κδ) · σ ${f2(sh.sigma_ticks, 2)} ticks</div></div>
          <div><div class="k">Quotes now</div><div class="v">${sh.quotes ? fmtPx(sh.quotes.bid) + " / " + fmtPx(sh.quotes.ask) : "—"}</div><div class="s">queue ahead ${sh.orders?.bid ? f2(sh.orders.bid.queue_ahead, 1) : "—"} / ${sh.orders?.ask ? f2(sh.orders.ask.queue_ahead, 1) : "—"}</div></div></div>
        <div class="ch" style="height:150px;margin-top:10px"><canvas id="alS"></canvas></div>
        <div class="form" style="margin-top:8px"><label>γ risk aversion<input id="shG" value="${sh.params.gamma}" size="5"></label><label>Quote $<input id="shQ" value="${sh.params.quote_usd}" size="7"></label><label>Max inventory (quotes)<input id="shM" value="${sh.params.max_q}" size="4"></label><label>Latency ms<input id="shL" value="${sh.params.latency_ms}" size="5"></label><label>Alpha skew<select id="shA"><option value="1" ${sh.params.use_alpha ? "selected" : ""}>on</option><option value="0" ${sh.params.use_alpha ? "" : "selected"}>off</option></select></label><button class="btn" id="shGo">Apply &amp; reset</button></div>
        <div class="note">Orders join the back of the real queue, move up as size ahead is traded or cancelled (pro rata), and fill only when real trades reach them, after the configured latency. Nothing is sent to an exchange.</div>`)}
    </div>`;
  wireSeg("alC", (x) => { P.alphaCoin = x; SCREENS.alpha(); });
  wireSeg("alH", (x) => { P.alphaH = x; SCREENS.alpha(); });
  new Bars($("alIC"), { fmt: (v) => v.toFixed(3), name: "IC" }).set(H.map((k) => ({ label: k + "s", v: a.by_h[k].ic, lo: a.by_h[k].ic_lo, hi: a.by_h[k].ic_hi, n: a.by_h[k].n_indep })));
  new Bars($("alW"), { fmt: (v) => (v * 100).toFixed(1) + "%", name: "weight", color: () => COL.logit }).set(a.experts.map((e, i) => ({ label: e, v: h.weights[i], tip: `${e} · IC ${f2(h.ic_experts?.[i], 3)}` })));
  new Bars($("alK"), { horizontal: true, fmt: (v) => v.toFixed(2), name: "coefficient", p: { l: 130, r: 12, t: 6, b: 24 } }).set(coefs.map(([k, v]) => ({ label: k, v })));
  if (sh.curve?.length) new Line($("alS"), { series: [{ key: "p", label: "P&L", color: COL.logit, area: true }], yFmt: (v) => "$" + v.toFixed(2), xFmt: (t) => new Date(t).toISOString().slice(11, 16), tipX: (t) => new Date(t).toISOString().slice(11, 19), refs: [{ v: 0, color: COL.t3 }] }).set(sh.curve.map((x) => x[0]), { p: sh.curve.map((x) => x[1]) });
  $("shGo").onclick = async () => { await post("micro/shadow", { gamma: +$("shG").value, quote_usd: +$("shQ").value, max_q: +$("shM").value, latency_ms: +$("shL").value, use_alpha: $("shA").value === "1", reset: true }); SCREENS.alpha(); };
  every("alpha", 4000, () => { if (!document.activeElement || !document.activeElement.closest("#scr-alpha .form")) SCREENS.alpha(); });
};

// ================================================================ EXECUTION: venue, SOR, Almgren-Chriss, native core
SCREENS.exec = async function () {
  const el = $("scr-exec");
  const [ex, sor, ac, nb] = await Promise.all([apx("exec").catch((e) => ({ error: e.message })), apx(`exec/sor?coin=${P.sor.coin}&side=${P.sor.side}&usd=${P.sor.usd}`).catch((e) => ({ error: e.message })),
    apx(`exec/ac?coin=${P.ac.coin}&usd=${P.ac.usd}&minutes=${P.ac.minutes}`).catch((e) => ({ error: e.message })), apx("native/bench").catch(() => null)]);
  const acc = ex.account || {}, bench = nb?.result;
  el.innerHTML = `<div class="bar"><h1>Execution desk</h1><span class="pill">${ex.auto ? "AUTO-TRADE · Bybit " + ex.venue : "observe-only · paper"}</span><button class="btn ghost" id="exKeys">Venue keys…</button></div>
    <p class="lead">How an order should be worked, measured on live books. <b>Smart order routing</b> fills a parent order level-by-level at the best fee-inclusive price across venues. <b>Almgren–Chriss</b> trades off market impact against price risk, with volatility from live 1-minute bars, temporary impact fitted to the cost of walking the live Bybit book, and permanent impact from the live Kyle's λ. Venue execution goes to <b>Bybit Demo Trading or Testnet only</b> (demo funds), never a real-money account.</p>
    <div class="grid">
      ${card("c12", "Venue · Bybit demo / testnet", `<div class="kgrid">
        <div><div class="k">Venue</div><div class="v">${ex.venue || "—"}</div><div class="s">${ex.configured ? "keys …" + (ex.keys?.[ex.venue]?.key_last4 || "") : "no keys: paper only"}</div></div>
        <div><div class="k">Mode</div><div class="v ${ex.auto ? "up" : ""}">${ex.auto ? "AUTO-TRADE" : "observe-only"}</div><div class="s">${ex.last_error ? '<span class="down">' + ex.last_error + "</span>" : "harness decisions mirrored when ON"}</div></div>
        <div><div class="k">Demo equity</div><div class="v">${acc.equity != null ? usd(acc.equity) : "—"}</div><div class="s">${acc.available != null ? "available " + usd(acc.available) : acc.error || ""}</div></div>
        <div><div class="k">Venue positions</div><div class="v">${(acc.positions || []).length}</div><div class="s">${(acc.positions || []).map((p) => `${p.symbol} ${p.side} ${p.size}${p.bot ? "" : " (manual)"}`).join(" · ") || "—"}</div></div>
        <div><div class="k">API latency</div><div class="v">${acc.api_latency_ms != null ? f2(acc.api_latency_ms, 0) + "ms" : "—"}</div><div class="s">signed REST round trip</div></div></div>
        <div class="form" style="margin-top:10px"><button class="btn ${ex.auto ? "danger" : ""}" id="exAuto" ${ex.configured ? "" : "disabled"}>${ex.auto ? "Turn AUTO-TRADE off" : "Turn AUTO-TRADE on"}</button><button class="btn ghost" id="exTest" ${ex.configured ? "" : "disabled"}>Test connection</button>
        <span class="dim" style="font-size:11px">Entry: IOC limit capped ${S.state?.config?.max_entry_slip_bps ?? 10}bp past the decision price · exchange backstop stop at 1.5× bracket · managed stop exits chase with reduce-only IOC · KILL cancels and flattens.</span></div>
        ${(ex.fills || []).length ? `<table class="data" style="margin-top:10px"><tr><th class="l">Time</th><th class="l">Symbol</th><th class="l">Action</th><th>Qty</th><th>Price</th><th>Slip</th><th>Latency</th></tr>${ex.fills.map((f) => `<tr><td class="l">${utc(f.t, true)}</td><td class="l">${f.symbol}</td><td class="l">${f.action}</td><td>${f.qty}</td><td>${fmtPx(f.price)}</td><td>${f.slip_bps != null ? bp(f.slip_bps) : "—"}</td><td>${f.latency_ms != null ? f2(f.latency_ms, 0) + "ms" : "—"}</td></tr>`).join("")}</table>` : ""}`)}
      ${card("c12", `Pre-trade risk gateway <span class="dim" style="font:11px var(--sans)">· every live order passes these checks before it is sent</span>`, `<div id="gwBox"><div class="loading">Loading the gateway…</div></div>`)}
      ${card("c6", "Smart order router · live depth", `<div class="form"><label>Coin<select id="soC">${["BTC", "ETH", "SOL"].map((x) => `<option ${x === P.sor.coin ? "selected" : ""}>${x}</option>`).join("")}</select></label><label>Side<select id="soS"><option value="1" ${P.sor.side > 0 ? "selected" : ""}>Buy</option><option value="-1" ${P.sor.side < 0 ? "selected" : ""}>Sell</option></select></label><label>Notional $<input id="soU" value="${P.sor.usd}" size="10"></label><button class="btn" id="soGo">Route</button></div>
        ${sor.error ? `<div class="banner">${sor.error}</div>` : `<div class="kgrid" style="margin-top:10px"><div><div class="k">Routed cost (fees incl.)</div><div class="v">${bp(sor.routed_cost_bps, 2)}</div><div class="s">vs mid ${fmtPx(sor.ref_mid)}</div></div><div><div class="k">Saving vs best single venue</div><div class="v up">${bp(sor.saving_vs_best_single_bps, 2)}</div><div class="s">$${fmtBig((sor.saving_vs_best_single_bps || 0) * 1e-4 * sor.usd)} on this ticket</div></div></div>
        <table class="data" style="margin-top:8px"><tr><th class="l">Venue</th><th>Allocation</th><th>Impact</th><th>Fee</th><th>All-in alone</th></tr>${Object.entries(sor.single_venue).map(([k, v]) => `<tr><td class="l">${v.label}</td><td>${sor.allocation[k] ? pct(sor.allocation[k].pct, 1) : "—"}</td><td>${bp(v.impact_bps, 2)}</td><td>${v.fee_bps}bp</td><td>${v.cost_bps != null ? bp(v.cost_bps, 2) : "can't fill"}</td></tr>`).join("")}</table><div class="note">${sor.note}</div>`}`)}
      ${card("c6", "Almgren–Chriss · calibrated live", `<div class="form"><label>Coin<select id="acC">${["BTC", "ETH", "SOL"].map((x) => `<option ${x === P.ac.coin ? "selected" : ""}>${x}</option>`).join("")}</select></label><label>Notional $<input id="acU" value="${P.ac.usd}" size="10"></label><label>Horizon (min)<input id="acM" value="${P.ac.minutes}" size="4"></label><button class="btn" id="acGo">Solve</button></div>
        ${ac.error ? `<div class="banner">${ac.error}</div>` : `<div class="kgrid" style="margin-top:10px"><div><div class="k">σ</div><div class="v">${f2(ac.sigma_bps_per_sqrt_s, 2)}bp/√s</div><div class="s">${f2(ac.sigma_bps_over_horizon, 0)}bp over the horizon</div></div><div><div class="k">η (temporary)</div><div class="v">${ac.eta_bps_per_usd_per_s.toExponential(2)}</div><div class="s">bp per $/s, from the book walk</div></div><div><div class="k">γ (permanent)</div><div class="v">${f2(ac.gamma_bps_per_musd, 2)}bp/$M</div><div class="s">${ac.gamma_source}</div></div></div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px"><div class="ch" style="height:200px"><canvas id="acF"></canvas></div><div class="ch" style="height:200px"><canvas id="acT"></canvas></div></div>
        <div class="note">Left: efficient frontier (expected cost vs its standard deviation) as risk aversion λ rises: TWAP at the top-right, front-loaded schedules bottom-left. Right: optimal holdings for λ = ${ac.schedule.lambda} vs TWAP.</div>`}`)}
      ${card("c12", "Native core · C++ order book vs Python, same 300k-message stream", bench ? `<div class="kgrid"><div><div class="k">C++ median / p99 / p99.9</div><div class="v">${f2(bench.cpp.p50, 0)} / ${f2(bench.cpp.p99, 0)} / ${f2(bench.cpp["p99.9"], 0)} ns</div><div class="s">${f2(bench.cpp.throughput_mops, 1)}M ops/s (incl. timing)</div></div><div><div class="k">Python median / p99</div><div class="v">${f2(bench.python.p50, 0)} / ${f2(bench.python.p99, 0)} ns</div><div class="s">${f2(bench.python.throughput_mops, 2)}M ops/s</div></div><div><div class="k">Speed-up (median)</div><div class="v up">${f2(bench.speedup_median, 1)}×</div><div class="s">final BBO agrees: ${bench.final_bbo_agrees ? "yes" : "NO"}</div></div><div><div class="k">Design</div><div class="v" style="font-size:12px">flat tick array · intrusive FIFO · open-addressing id map</div><div class="s">zero allocation on the hot path · ${bench.compiler}</div></div></div>
        <table class="data" style="margin-top:8px"><tr><th class="l">Op</th><th>C++ p50</th><th>C++ p99</th><th>Python p50</th><th>Python p99</th></tr>${Object.entries(bench.by_kind).map(([k, v]) => `<tr><td class="l">${k}</td><td>${f2(v.cpp.p50, 0)}ns</td><td>${f2(v.cpp.p99, 0)}ns</td><td>${f2(v.python.p50, 0)}ns</td><td>${f2(v.python.p99, 0)}ns</td></tr>`).join("")}</table><div class="note">${bench.note}</div>` : `<div class="loading">Benchmarking (≈20s)…</div>`)}
    </div>`;
  window.renderGateway?.();
  $("exKeys").onclick = keysDialog;
  if ($("exAuto")) $("exAuto").onclick = async () => { if (!ex.auto && !confirm(`Turn AUTO-TRADE on? Harness trades will be sent to Bybit ${ex.venue} (demo funds).`)) return; const r = await post("config", { auto: !ex.auto }); if (r.error) alert(r.error); SCREENS.exec(); };
  if ($("exTest")) $("exTest").onclick = async () => { const r = await post("exec/test", {}).catch((e) => ({ error: e.message })); alert(r.error ? "Connection failed: " + r.error : `Connected · equity ${usd(r.equity)}`); SCREENS.exec(); };
  $("soGo").onclick = () => { P.sor = { coin: $("soC").value, side: +$("soS").value, usd: +$("soU").value || 1e6 }; SCREENS.exec(); };
  $("acGo").onclick = () => { P.ac = { coin: $("acC").value, usd: +$("acU").value || 5e6, minutes: +$("acM").value || 30 }; SCREENS.exec(); };
  if (!ac.error) {
    const fr = ac.frontier.slice().sort((a, b) => a.sd_cost_bps - b.sd_cost_bps);
    new Line($("acF"), { series: [{ key: "e", label: "expected cost", color: COL.logit }], markers: true, yFmt: (v) => v.toFixed(2) + "bp", xFmt: (v) => v.toFixed(0) + "bp", tipX: (v) => "σ(cost) " + v.toFixed(1) + "bp" }).set(fr.map((x) => x.sd_cost_bps), { e: fr.map((x) => x.e_cost_bps) });
    const n = ac.schedule.holdings.length; new Line($("acT"), { series: [{ key: "ac", label: "Almgren–Chriss", color: COL.logit, area: true }, { key: "tw", label: "TWAP", color: COL.base, dash: true }], yFmt: (v) => (v * 100).toFixed(0) + "%", xFmt: (v) => ((v / (n - 1)) * ac.minutes).toFixed(0) + "m", tipX: (v) => "slice " + v })
      .set([...Array(n).keys()], { ac: ac.schedule.holdings, tw: [...Array(n).keys()].map((i) => 1 - i / (n - 1)) });
  }
  if (!bench) setTimeout(() => S.screen === "exec" && SCREENS.exec(), 8000);
};

// ================================================================ LAB: strategy validation on real history
SCREENS.lab = async function () {
  const el = $("scr-lab"); let fams = P.fams;
  if (!fams) try { fams = P.fams = await apx("lab/families"); } catch (e) { el.innerHTML = `<div class="banner">${e.message}</div>`; return; }
  const f = P.labForm, r = P.lab;
  el.innerHTML = `<div class="bar"><h1>Strategy lab</h1><span class="dim">real ${window.DATA_VENUE || "Bybit"} history · costs + funding · overfitting statistics</span></div>
    <p class="lead">Test a trading idea the way a risk committee would. Pick a strategy family (every parameter combination counts as a <b>trial</b>) or upload your own position series. The lab charges fees, half-spread and funding, then asks the questions that kill most backtests: is the best Sharpe still significant after correcting for the number of trials (<b>Deflated Sharpe</b>)? Does the in-sample winner hold up out of sample (<b>PBO</b> via combinatorially-symmetric cross-validation)? Does it survive <b>walk-forward</b> selection, higher costs, and real market <b>capacity</b>?</p>
    <div class="card"><div class="form">
      <label>Symbol<input id="lbS" value="${f.symbol}" size="11"></label>
      <label>Bars<select id="lbI">${[["5", "5m"], ["15", "15m"], ["60", "1h"], ["240", "4h"], ["D", "1d"]].map(([v, l]) => `<option value="${v}" ${v === f.interval ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label>Days<input id="lbD" value="${f.days}" size="5"></label>
      <label>Strategy<select id="lbF">${Object.keys(fams).map((k) => `<option value="${k}" ${k === f.family ? "selected" : ""}>${k.replace("_", " ")}</option>`).join("")}<option value="csv" ${f.family === "csv" ? "selected" : ""}>my signal (CSV)</option></select></label>
      <label>Taker fee bp<input id="lbC" value="${f.fee_bps}" size="4"></label>
      <button class="btn" id="lbGo">Run</button><span class="dim" id="lbMsg" style="font-size:11px">${f.family !== "csv" ? fams[f.family]?.desc || "" : "Paste lines of timestamp,position (ms, s or ISO; position −1…1)."}</span></div>
      <textarea id="lbCsv" rows="4" style="width:100%;margin-top:8px;display:${f.family === "csv" ? "block" : "none"}" placeholder="2025-06-01T00:00:00Z,1&#10;2025-06-03T08:00:00Z,-0.5">${f.csv || ""}</textarea></div>
    <div id="lbOut">${r ? "" : `<div class="empty" style="padding:40px">Choose a strategy and press Run. Hourly bars over a year take a few seconds.</div>`}</div>`;
  $("lbF").onchange = () => { f.family = $("lbF").value; SCREENS.lab(); };
  $("lbGo").onclick = runLab;
  if (r) drawLab(r);
};
async function runLab() {
  const f = P.labForm;
  Object.assign(f, { symbol: $("lbS").value.toUpperCase(), interval: $("lbI").value, days: +$("lbD").value, family: $("lbF").value, fee_bps: +$("lbC").value, csv: $("lbCsv").value });
  $("lbOut").innerHTML = `<div class="loading">Downloading history and running ${f.family === "csv" ? "your signal" : "every parameter combination"}…</div>`;
  const body = { ...f, family: f.family === "csv" ? "momentum" : f.family, csv: f.family === "csv" ? f.csv : null };
  for (let i = 0; i < 120; i++) {
    let j; try { j = await post("lab/run", body); } catch (e) { $("lbOut").innerHTML = `<div class="banner">${e.message}</div>`; return; }
    if (j.status === "done") { P.lab = j.result; drawLab(j.result); return; }
    if (j.status === "error") { $("lbOut").innerHTML = `<div class="banner">${j.error}</div>`; return; }
    await new Promise((r) => setTimeout(r, 1500));
  }
}
function drawLab(r) {
  const m = r.metrics, v = r.verdict, pb = r.pbo || {};
  $("lbOut").innerHTML = `<div class="grid" style="margin-top:12px">
    <div class="card c12 verdict ${v.pass ? "ok" : "no"}"><b class="big ${v.pass ? "up" : "down"}">${v.label}</b> <span class="dim">· ${r.symbol} · ${r.family} · best of ${r.n_trials} trial${r.n_trials > 1 ? "s" : ""}: ${Object.entries(r.best).map(([k, x]) => k + "=" + x).join(", ")} · ${r.n_bars.toLocaleString()} bars · costs ${f2(r.cost_bps, 2)}bp per unit turnover (fee ${r.fee_bps} + ½ spread ${f2(r.spread_bps, 2)})</span><ul>${v.notes.map((n) => `<li>${n}</li>`).join("")}</ul></div>
    ${kpi("c2", "Sharpe (ann.)", f2(m.sharpe, 2), `90% CI [${f2(m.sharpe_ci[0], 2)}, ${f2(m.sharpe_ci[1], 2)}]`)}
    ${kpi("c2", "Deflated Sharpe", f2(m.dsr, 3), `PSR ${f2(m.psr, 3)} · noise max ${f2(m.sr0_annual, 2)}`)}
    ${kpi("c2", "PBO", pb.pbo != null ? pct(pb.pbo, 0) : "—", pb.n_splits ? `${pb.n_splits} CSCV splits · P(OOS loss) ${pct(pb.p_oos_loss, 0)}` : "needs ≥ 2 trials")}
    ${kpi("c2", "Walk-forward Sharpe", f2(r.walk_forward.sharpe, 2), `return ${pct(r.walk_forward.ret, 1)} · ${r.walk_forward.folds.length} folds`)}
    ${kpi("c2", "CAGR · max DD", `${pct(m.cagr, 1)}`, `max drawdown ${pct(m.max_dd, 1)} · Calmar ${f2(m.calmar, 2)}`)}
    ${kpi("c2", "Track record needed", m.min_trl_years === null || !isFinite(m.min_trl_years) ? "∞" : f2(m.min_trl_years, 1) + "y", `have ${f2(m.track_years, 2)}y · Sortino ${f2(m.sortino, 2)}`)}
    ${card("c8", `Equity · best config vs buy &amp; hold ${leg([[COL.logit, "strategy (net)", "ln"], [COL.base, "buy & hold", "dash"]])}`, `<div class="ch" style="height:260px"><canvas id="lbE"></canvas></div>`)}
    ${card("c4", "Every trial · Sharpe", `<div class="ch" style="height:260px"><canvas id="lbT"></canvas></div><div class="note">The spread of trial Sharpes sets the luck bar the Deflated Sharpe uses.</div>`)}
    ${card("c4", "CSCV · rank logit of the in-sample winner out of sample", `<div class="ch" style="height:220px"><canvas id="lbP"></canvas></div><div class="note">Left of 0 = the in-sample winner ranked below median out of sample. PBO = share of mass left of 0.${pb.degradation_slope != null ? " IS→OOS Sharpe slope " + f2(pb.degradation_slope, 2) + "." : ""}</div>`)}
    ${card("c4", "Cost sensitivity", `<div class="ch" style="height:220px"><canvas id="lbC2"></canvas></div><div class="note">Break-even ≈ <b>${f2(m.breakeven_cost_bps, 1)}bp</b> per unit turnover · turnover ${f2(m.turnover_per_year, 0)}×/yr · funding paid ${pct(m.funding_paid, 2)}.</div>`)}
    ${card("c4", "Signal IC decay · position vs forward return", `<div class="ch" style="height:220px"><canvas id="lbI2"></canvas></div><div class="note">How long the information lasts, in bars.</div>`)}
    ${card("c7", "Walk-forward · choose on the past, trade the next fold", `<table class="data"><tr><th class="l">Fold</th><th class="l">Picked</th><th>IS Sharpe</th><th>OOS Sharpe</th><th>OOS return</th></tr>${r.walk_forward.folds.map((x) => `<tr><td class="l">${new Date(x.t0).toISOString().slice(0, 10)} → ${new Date(x.t1).toISOString().slice(0, 10)}</td><td class="l">${Object.entries(r.trials[x.pick]?.params || {}).map(([k, y]) => k + "=" + y).join(", ")}</td><td>${f2(x.is_sr, 2)}</td><td class="${x.oos_sr >= 0 ? "up" : "down"}">${f2(x.oos_sr, 2)}</td><td class="${x.oos_ret >= 0 ? "up" : "down"}">${pct(x.oos_ret, 1)}</td></tr>`).join("")}</table>`)}
    ${card("c5", "Capacity · from the live book", `<div class="kgrid"><div><div class="k">Depth within ±1%</div><div class="v">$${fmtBig(r.capacity.depth_1pct_usd)}</div></div><div><div class="k">Daily volume</div><div class="v">$${fmtBig(r.capacity.adv_usd)}</div></div><div><div class="k">Ticket at impact budget</div><div class="v">$${fmtBig(r.capacity.ticket_at_budget_usd)}</div><div class="s">square-root law, budget ${f2(r.capacity.impact_budget_bps, 1)}bp</div></div><div><div class="k">Capital at 10% participation</div><div class="v">$${fmtBig(r.capacity.capital_at_10pct_participation)}</div></div></div>`)}
  </div>`;
  new Line($("lbE"), { series: [{ key: "s", label: "strategy", color: COL.logit, area: true }, { key: "b", label: "buy & hold", color: COL.base, dash: true }], yFmt: (x) => x.toFixed(2) + "×", xFmt: (t) => new Date(t).toISOString().slice(2, 7), tipX: (t) => new Date(t).toISOString().slice(0, 10), refs: [{ v: 1, color: COL.t3 }] })
    .set(r.equity.map((x) => x[0]), { s: r.equity.map((x) => x[1]), b: r.buy_hold.map((x) => x[1]) });
  new Bars($("lbT"), { fmt: (x) => x.toFixed(2), name: "Sharpe", labelEvery: Math.ceil(r.trials.length / 8) }).set(r.trials.map((t, i) => ({ label: String(i + 1), v: t.sharpe, tip: Object.entries(t.params).map(([k, y]) => k + "=" + y).join(", ") })));
  if (pb.logits) { const bins = [-3, -2, -1, 0, 1, 2, 3]; new Bars($("lbP"), { fmt: (x) => x.toFixed(0), name: "splits", color: (x, d) => (d.mid < 0 ? COL.down : COL.up) }).set(bins.slice(0, -1).map((b, i) => ({ label: b + "…" + bins[i + 1], v: pb.logits.filter((l) => (i === 0 ? l < bins[1] : i === bins.length - 2 ? l >= b : l >= b && l < bins[i + 1])).length, mid: b + 0.5 }))); }
  new Line($("lbC2"), { series: [{ key: "s", label: "Sharpe", color: COL.logit }], markers: true, yFmt: (x) => x.toFixed(1), xFmt: (x) => x + "bp", tipX: (x) => "cost " + x + "bp", refs: [{ v: 0, color: COL.t3 }] }).set(r.cost_sensitivity.map((x) => x.cost_bps), { s: r.cost_sensitivity.map((x) => x.sharpe) });
  new Bars($("lbI2"), { fmt: (x) => x.toFixed(3), name: "IC" }).set(r.ic_decay.map((x) => ({ label: x.h + "", v: x.ic, tip: x.h + " bars ahead" })));
}

// ================================================================ ARENA: the same scoring outside markets
SCREENS.arena = async function () {
  const el = $("scr-arena");
  const [w, m] = await Promise.all([apx("arena/weather"), apx("arena/markets")]);
  const W = w.result, Mk = m.result;
  el.innerHTML = `<div class="bar"><h1>Forecast arena</h1><span class="dim">the harness's scoring engine on forecasts that aren't about markets</span></div>
    <p class="lead">A probability is only useful if it is <b>calibrated</b> and beats a simple baseline. The arena applies the same proper scores, reliability diagrams and bootstrap intervals to public forecasts: <b>weather services</b> (the rain probability Open-Meteo issued 1 to 5 days earlier vs whether it rained) and <b>prediction-market crowds</b> (Manifold's probability one week before close vs the resolution). It's the same discipline the trading models are held to, and a useful sanity check of the method.</p>
    <div class="grid">
      ${W ? `${kpi("c3", "Rain · day-1 forecast skill", pct(W.pooled[0]?.skill, 1), `Brier skill vs climatology · 90% CI [${pct(W.pooled[0]?.skill_ci?.[0], 0)}, ${pct(W.pooled[0]?.skill_ci?.[1], 0)}]`)}
        ${kpi("c3", "Rain · AUC day 1 → day 5", W.pooled.map((p) => f2(p.auc, 2)).join(" → "), "discrimination decays with lead time")}
        ${card("c6", `Brier skill vs climatology by lead time · ${W.cities.length} cities · ${W.past_days} days`, `<div class="ch" style="height:230px"><canvas id="arL"></canvas></div><div class="note">${W.note}</div>`)}
        ${card("c6", `Reliability · rain probability issued 1 day ahead ${leg([[COL.logit, "day 1", "ln"], [COL.gbm, "day 5", "ln"]])}`, `<div class="ch" style="height:230px"><canvas id="arR"></canvas></div>`)}
        ${card("c12", "By city · table view", `<div style="overflow:auto"><table class="data"><tr><th class="l">City</th><th>Rain rate</th>${W.cities[0].leads.map((l) => `<th>Day ${l.lead_days} skill</th><th>Temp MAE</th>`).join("")}</tr>${W.cities.map((c) => `<tr><td class="l">${c.city}</td><td>${pct(c.rain_rate, 0)}</td>${c.leads.map((l) => `<td class="${(l.skill || 0) >= 0 ? "up" : "down"}">${pct(l.skill, 0)}</td><td>${f2(l.temp_mae, 2)}°C</td>`).join("")}</tr>`).join("")}</table></div><div class="note">Source: ${W.source}. Event: ${W.event}.</div>`)}` : `<div class="card c12"><div class="loading">Scoring weather forecasts for ${8} cities (≈30s)…</div></div>`}
      ${Mk ? `${kpi("c3", "Crowd Brier skill (7 days out)", pct(Mk.score.skill, 1), `90% CI [${pct(Mk.score.skill_ci?.[0], 0)}, ${pct(Mk.score.skill_ci?.[1], 0)}] · n=${Mk.score.n}`)}
        ${kpi("c3", "Crowd AUC · ECE", `${f2(Mk.score.auc, 3)} · ${f2(Mk.score.ece, 3)}`, `base rate YES ${pct(Mk.score.base_rate, 0)}`)}
        ${card("c6", "Reliability · Manifold crowd one week before close", `<div class="ch" style="height:230px"><canvas id="arM"></canvas></div>`)}
        ${card("c6", "Resolved markets · sample", `<div style="max-height:260px;overflow:auto"><table class="data"><tr><th class="l">Question</th><th>P (7d before)</th><th>Resolved</th></tr>${Mk.markets.slice(0, 50).map((x) => `<tr><td class="l" style="white-space:normal;max-width:520px"><a href="${x.url}" target="_blank" rel="noopener">${x.question}</a></td><td>${pct(x.p, 0)}</td><td class="${x.y ? "up" : "down"}">${x.y ? "YES" : "NO"}</td></tr>`).join("")}</table></div><div class="note">${Mk.source}.</div>`)}` : `<div class="card c12"><div class="loading">Pulling resolved Manifold markets (≈20s)…</div></div>`}
    </div>`;
  if (W) {
    new Bars($("arL"), { fmt: (x) => (x * 100).toFixed(0) + "%", name: "Brier skill" }).set(W.pooled.map((p) => ({ label: "day " + p.lead_days, v: p.skill, lo: p.skill_ci?.[0], hi: p.skill_ci?.[1], n: p.n })));
    const d1 = W.pooled[0], d5 = W.pooled[W.pooled.length - 1];
    if (d1?.reliability) new Reliability($("arR")).set([{ name: "day " + d5.lead_days, color: COL.gbm, bins: d5.reliability }, { name: "day 1", color: COL.logit, bins: d1.reliability }]);
  }
  if (Mk?.score?.reliability) new Reliability($("arM")).set([{ name: "crowd", color: COL.logit, bins: Mk.score.reliability }]);
  if (!W || !Mk) setTimeout(() => S.screen === "arena" && SCREENS.arena(), 6000);
};

// ================================================================ ACADEMY
const LESSONS = [
  ["Proper scores & calibration", "eval", "A forecast of 70% should come true 70% of the time. <b>Log loss</b> and <b>Brier</b> are <i>proper</i> scores: you can only minimise them by reporting what you actually believe. The reliability diagram plots forecast vs outcome frequency; the diagonal is perfect calibration.", "Open Evaluation, pick a question, and compare the calibrated curve with the raw model."],
  ["Base rates and skill", "eval", "Beating 50% means nothing if the event happens 60% of the time. Skill = 1 − score(model) / score(baseline), where the baseline is the trailing base rate the model was shown. Tessera blends model and base rate with a weight w fitted on past windows: w = 0 says 'the model adds nothing'.", "Find a question where w is near 0, then one where it is near 1."],
  ["Independent windows", "valid", "Hourly forecasts made every 5 minutes overlap 11/12 of the time, and so do their outcomes. Counting each one as fresh evidence overstates certainty ~12×. Every interval in Tessera uses one window per symbol per horizon.", "Validation shows n for each symbol: that's the honest sample size."],
  ["Order-flow imbalance & microprice", "micro", "Prices move when the queue at the touch is depleted. OFI (Cont, Kukanov & Stoikov) counts net additions to the bid minus the ask. With more size on the bid, the next move is more likely up, so the <b>microprice</b> leans toward the ask.", "Watch the queue-model chart: P(up) rises with imbalance."],
  ["Lead-lag between venues", "micro", "The same asset trades on many venues, and information reaches them in a different order. Cross-correlating returns at millisecond lags shows who moves first. Feed latency and clock offsets must be removed, or you measure your network, not the market.", "Compare peak lag on arrival with the lead in exchange time."],
  ["Adverse selection & markouts", "alpha", "A market maker earns the spread but loses to informed traders. A <b>markout</b> is the mid move after your fill: consistently negative markouts mean you are being picked off. Queue position and latency decide which fills you get.", "Raise the shadow MM's latency and watch the markouts."],
  ["Market making (GLFT)", "alpha", "Guéant–Lehalle–Fernandez-Tapia: quote around a reservation price skewed against your inventory, with a half-spread set by risk aversion γ, volatility σ and the fill-intensity decay κ fitted from live trades.", "Change γ and see the quotes widen and inventory shrink."],
  ["Online learning & regime switching", "alpha", "Markets change. Recursive least squares updates a model after every observation with a forgetting factor; a fixed-share ensemble moves weight to the expert that is working now, without retraining from scratch.", "Watch the expert weights shift between book, flow and cross-venue experts."],
  ["Backtest overfitting", "lab", "Try enough parameters and something will look great. The <b>Deflated Sharpe</b> asks whether the best Sharpe beats the best you'd expect from that many trials of pure noise. <b>PBO</b> asks how often the in-sample winner is below median out of sample.", "Run momentum (6 trials) then mean reversion (12 trials) and compare the luck bar."],
  ["Transaction costs & capacity", "lab", "A strategy that turns over 300×/year needs a big edge per trade. The break-even cost is where net returns hit zero. Capacity follows the square-root impact law: cost ∝ σ·√(size / volume).", "Compare break-even cost with the venue fee for a fast strategy."],
  ["Optimal execution (Almgren–Chriss)", "exec", "Trading fast pays market impact; trading slow takes price risk. The efficient frontier traces the trade-off; a risk-averse trader front-loads.", "Double the order size and watch the frontier move."],
  ["Smart order routing", "exec", "Liquidity is fragmented. Walking each venue's book with its fee shows where to send each slice. Fees matter as much as depth: a deep book with a 60bp fee loses to a thinner 5bp book.", "Route $5M of BTC and look at the allocation."],
  ["Self-improving models, safely", "models", "Automatic model search overfits just like manual search. Tessera lets challengers run in shadow on live data, compares them on the same windows, and promotes one only when the improvement survives a multiple-testing correction.", "Read the lineage: most challengers are retired, which is correct."],
  ["Inside a matching engine", "hft", "Price-time priority, O(1) cancels with intrusive queues, no allocation on the hot path. The C++ book in Tessera handles an op in tens of nanoseconds; the HFT simulator shows the same mechanics with agents.", "Open the HFT simulator, or the native-core benchmark on Execution."],
];
SCREENS.learn = function () {
  $("scr-learn").innerHTML = `<div class="bar"><h1>Academy</h1><span class="dim">${LESSONS.length} lessons, each linked to a live screen</span></div>
    <p class="lead">The ideas behind every screen, in plain language. Each lesson ends with something to try on live data.</p>
    <div class="grid">${LESSONS.map(([t, scr, body, tryit], i) => card("c6", `${String(i + 1).padStart(2, "0")} · ${t}`, `<div class="lesson">${body}</div><div class="form" style="margin-top:6px"><button class="btn ghost" data-go="${scr}">${scr === "hft" ? "Open HFT simulator ↗" : "Open " + scr + " →"}</button><span class="dim" style="font-size:11px">${tryit}</span></div>`)).join("")}</div>`;
  document.querySelectorAll("#scr-learn [data-go]").forEach((b) => (b.onclick = () => (b.dataset.go === "hft" ? (location.href = "/hft") : show(b.dataset.go))));
};

// ================================================================ dialogs
function dialog(html, wire) { $("dlg").innerHTML = html; $("modal").classList.add("on"); wire?.(); }
function closeDialog() { $("modal").classList.remove("on"); }
$("modal").onclick = (e) => { if (e.target.id === "modal") closeDialog(); };

async function keysDialog() {
  const ex = await apx("exec").catch(() => ({}));
  const k = ex.keys || {};
  dialog(`<h2>Venue keys</h2><p class="dim" style="margin:0">Bybit <b>Demo Trading</b> (demo funds on the real order book) or <b>Testnet</b> only. Keys are stored in <code>data/.env</code> with owner-only permissions, are never logged, and are never sent back to the browser (only the last 4 characters). Create keys at bybit.com → Demo Trading → API.</p>
    <div class="row"><label>Venue<select id="kV"><option value="demo" ${ex.venue === "demo" ? "selected" : ""}>Bybit Demo Trading</option><option value="testnet" ${ex.venue === "testnet" ? "selected" : ""}>Bybit Testnet</option></select></label><label>Status<input disabled value="demo: ${k.demo?.configured ? "…" + k.demo.key_last4 : "not set"} · testnet: ${k.testnet?.configured ? "…" + k.testnet.key_last4 : "not set"}"></label>
    <label>API key<input id="kK" autocomplete="off" placeholder="leave blank to keep"></label><label>API secret<input id="kS" type="password" autocomplete="off" placeholder="leave blank to keep"></label></div>
    <div class="foot"><button class="btn ghost" id="kX">Cancel</button><button class="btn" id="kG">Save</button></div>`, () => {
    $("kX").onclick = closeDialog;
    $("kG").onclick = async () => { try { await post("exec/keys", { venue: $("kV").value, key: $("kK").value, secret: $("kS").value }); closeDialog(); if (S.screen === "exec") SCREENS.exec(); } catch (e) { alert(e.message); } };
  });
}
const CFG_FIELDS = [["min_edge_r", "Min EV (R)"], ["min_dir_margin", "Direction margin"], ["trade_trigger", "Trade trigger", ["all", "events"]], ["require_big_move", "Require big-move favoured", [true, false]],
  ["drift_action", "On drift alarm", ["pause", "base"]], ["entry_mode", "Entry", ["taker", "maker"]], ["max_entry_slip_bps", "IOC cap (bp)"], ["be_trigger_r", "Break-even after (R, 0 = off)"], ["be_offset_bps", "Break-even offset (bp)"],
  ["funding", "Charge funding", [true, false]], ["risk_pct", "Risk per trade"], ["explore_risk_mult", "Explore risk ×"], ["dynamic_sizing", "Dynamic sizing", [true, false]], ["dd_throttle", "Drawdown throttle"],
  ["max_positions", "Max positions"], ["max_same_side", "Max same side"], ["max_open_risk", "Max open risk"], ["max_leverage", "Max leverage"], ["max_notional", "Max notional $"], ["daily_loss_limit", "Daily loss limit"],
  ["taker_fee", "Taker fee"], ["maker_fee", "Maker fee"], ["slippage", "Model slippage"], ["ph_lambda", "Page-Hinkley λ"]];
function configDialog() {
  const c = S.state?.config; if (!c) return;
  dialog(`<h2>Strategy configuration</h2><p class="dim" style="margin:0">Changes apply to the next decision. Start a <b>new run</b> to keep results from different settings apart.</p>
    <div class="row">${CFG_FIELDS.map(([k, l, opts]) => `<label>${l}${opts ? `<select data-k="${k}">${opts.map((o) => `<option value="${o}" ${String(c[k]) === String(o) ? "selected" : ""}>${o}</option>`).join("")}</select>` : `<input data-k="${k}" value="${c[k]}">`}</label>`).join("")}
    <label>Allowed regimes (comma list, empty = all)<input id="cfR" value="${(c.allowed_regimes || []).join(", ")}"></label><label>New run label (optional)<input id="cfN" placeholder="e.g. maker entries + events only"></label></div>
    <div class="foot"><button class="btn ghost" id="cfX">Cancel</button><button class="btn" id="cfG">Apply</button></div>`, () => {
    $("cfX").onclick = closeDialog;
    $("cfG").onclick = async () => {
      const cfg = {}; document.querySelectorAll("#dlg [data-k]").forEach((e) => { const k = e.dataset.k, v = e.value; cfg[k] = v === "true" ? true : v === "false" ? false : isNaN(+v) || v === "" ? v : +v; });
      cfg.allowed_regimes = $("cfR").value.split(",").map((x) => x.trim()).filter(Boolean);
      try { const r = await post("config", { config: cfg, new_run: $("cfN").value || null }); if (r.error) alert(r.error); closeDialog(); } catch (e) { alert(e.message); }
    };
  });
}
async function universeDialog() {
  const u = await apx("universe");
  const act = new Set(u.active);
  dialog(`<h2>Universe</h2><p class="dim" style="margin:0">Top 100 ${window.DATA_VENUE || "Bybit"} USDT perpetuals by 24h turnover. Pick 3–30 symbols; Tessera downloads 35 days of history, rebuilds the walk-forward in the background, and swaps the live engine over when it's done.</p>
    ${u.rebuild.running || u.rebuild.message ? `<div class="banner" style="margin-top:8px">Rebuild: ${u.rebuild.message} ${u.rebuild.running ? "(" + pct(u.rebuild.progress, 0) + ")" : ""}</div>` : ""}
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:4px 10px;margin:12px 0;max-height:46vh;overflow:auto">${u.candidates.map((c) => `<label style="display:flex;gap:6px;align-items:center;font-size:12px"><input type="checkbox" value="${c.symbol}" ${act.has(c.symbol) ? "checked" : ""}> ${short(c.symbol)} <span class="dim" style="font-size:10px">$${fmtBig(c.turnover24)}</span></label>`).join("")}</div>
    <div class="foot"><button class="btn ghost" id="unX">Cancel</button><button class="btn" id="unG" ${u.rebuild.running ? "disabled" : ""}>Rebuild with selection</button></div>`, () => {
    $("unX").onclick = closeDialog;
    $("unG").onclick = async () => { const syms = [...document.querySelectorAll("#dlg input[type=checkbox]:checked")].map((x) => x.value); try { await post("universe", { symbols: syms }); closeDialog(); alert("Rebuild started. Progress shows in this dialog and the header."); } catch (e) { alert(e.message); } };
  });
}
async function askDialog(sym) {
  dialog(`<h2>ASK · ${sym.toUpperCase()}</h2><div class="loading">Fetching bars, computing features, asking every model…</div>`);
  let a; try { a = await apx("ask?symbol=" + encodeURIComponent(sym)); } catch (e) { $("dlg").innerHTML = `<h2>ASK</h2><div class="banner">${e.message}</div><div class="foot"><button class="btn ghost" onclick="closeDialog()">Close</button></div>`; return; }
  const ms = Object.keys(a.models);
  $("dlg").innerHTML = `<h2>ASK · ${short(a.symbol)} <span class="dim" style="font-weight:400;font-size:12px">${fmtPx(a.price)} · bar ${utc(a.t, true)} UTC · ${a.in_universe ? "in universe" : "outside the trained universe (pooled models, own base rates)"}</span></h2>
    <div class="sig-ctx">${a.regime ? `<span class="chip">${a.regime}</span>` : ""}${a.events.map((e) => `<span class="chip ev">${e}</span>`).join("")}<span class="chip">funding ${sgn(a.funding_bp, 2)}bp</span><span class="chip">stop ${fmtPx(a.levels.stop_dist)} (1σ·√12)</span></div>
    <table class="data" style="margin-top:10px"><tr><th class="l">Question</th><th>Base rate</th>${ms.map((m) => `<th>${MLBL[m]}</th>`).join("")}</tr>
      ${[["dir", 1, "P(up, 1h)"], ["long", 2, "P(long target first)"], ["short", 2, "P(short target first)"], ["big", 1, "P(|z| > 1.5)"], ["revert", 1, "P(touch EMA20)"]].map(([q, k, l]) => `<tr><td class="l">${l}</td><td>${pct(a.base[q][k])}</td>${ms.map((m) => `<td>${pct(a.models[m].cal[q][k])}</td>`).join("")}</tr>`).join("")}
      <tr><td class="l">EV long / short (after costs)</td><td></td>${ms.map((m) => `<td><span class="${a.models[m].ev_long >= 0 ? "up" : "down"}">${sgn(a.models[m].ev_long)}</span> / <span class="${a.models[m].ev_short >= 0 ? "up" : "down"}">${sgn(a.models[m].ev_short)}</span>R</td>`).join("")}</tr>
      <tr><td class="l">Probes: repeat · mirror gap · nested</td><td></td>${ms.map((m) => { const p = a.models[m].probes; return `<td>${p.repeat_max_diff === 0 ? "0" : f2(p.repeat_max_diff, 4)} · ${f2(p.mirror_gap, 3)} · ${p.nested_ok ? "ok" : "fail"}</td>`; }).join("")}</tr></table>
    <div class="note">Long bracket: stop ${fmtPx(a.levels.long[0])} / target ${fmtPx(a.levels.long[1])} · short: stop ${fmtPx(a.levels.short[0])} / target ${fmtPx(a.levels.short[1])}. A forecast, not advice.</div>
    <div class="foot"><button class="btn ghost" id="akX">Close</button>${S.state?.universe?.includes(a.symbol) ? `<button class="btn" id="akGo">Open chart</button>` : ""}</div>`;
  $("akX").onclick = closeDialog; if ($("akGo")) $("akGo").onclick = () => { closeDialog(); show("markets"); select(a.symbol); };
}

// ================================================================ command line & keys
const CMDS = [["ask SOL", "forecast any Bybit perp now, with probes"], ["sym ETH", "open a symbol on Markets"], ["eval · valid · trades · models · news", "harness screens (F2–F6)"], ["micro BTC · alpha ETH · exec · lab · arena · options · learn", "desk screens (F7–F12)"],
  ["lab momentum SOL 60", "backtest a family on a symbol and bar size"], ["primary evo", "logit · gbm · ens · evo"], ["explore on|off", "explore mode"], ["config", "strategy settings / new run"], ["keys", "demo / testnet API keys"], ["universe", "choose traded symbols"],
  ["run <label>", "start a new run"], ["report", "download the Markdown report"], ["alerts · notify", "alert inbox · push to Telegram / Discord"], ["ledger · risk", "forecast ledger · portfolio risk"], ["kill · unkill", "kill switch"]];
function openCmd() { $("cmd").classList.add("on"); $("cmdIn").value = ""; $("cmdOut").innerHTML = `<div class="hint">${CMDS.map(([c, d]) => `<code>${c}</code><span>${d}</span>`).join("")}</div>`; $("cmdIn").focus(); }
function closeCmd() { $("cmd").classList.remove("on"); }
$("cmdBtn").onclick = openCmd;
$("cmdIn").onkeydown = async (e) => {
  if (e.key === "Escape") return closeCmd();
  if (e.key !== "Enter") return;
  const [c, ...rest] = $("cmdIn").value.trim().split(/\s+/), arg = rest.join(" "), u = (x) => (x.toUpperCase().endsWith("USDT") ? x.toUpperCase() : x.toUpperCase() + "USDT");
  closeCmd();
  switch ((c || "").toLowerCase()) {
    case "ask": return askDialog(arg || S.sym);
    case "sym": case "s": show("markets"); return select(u(arg));
    case "eval": case "valid": case "trades": case "models": case "news": case "exec": case "arena": case "options": case "learn": case "log": case "markets": return show(c.toLowerCase());
    case "opt": case "vol": return show("options");
    case "micro": case "alpha": if (arg) P[c.toLowerCase() + "Coin"] = arg.toUpperCase(); return show(c.toLowerCase());
    case "lab": if (rest[0]) P.labForm.family = rest[0]; if (rest[1]) P.labForm.symbol = u(rest[1]); if (rest[2]) P.labForm.interval = rest[2]; if (rest[0]) labRunSoon(); else show("lab"); return;
    case "primary": return control({ primary: arg.toLowerCase() });
    case "explore": return control({ mode: arg === "off" ? "strict" : "explore" });
    case "kill": return control({ kill: true });
    case "unkill": return control({ kill: false });
    case "config": return configDialog();
    case "keys": return keysDialog();
    case "universe": return universeDialog();
    case "run": { const r = await post("config", { new_run: arg || "manual run" }); if (r.error) alert(r.error); return; }
    case "report": location.href = "/api/x/report.md"; return;
    case "alerts": return toggleDrawer(true);
    case "notify": return alertsDialog();
    case "ledger": show("valid"); return setTimeout(() => document.querySelector("#scr-valid .desk-x")?.scrollIntoView({ behavior: "smooth" }), 900);
    case "risk": show("trades"); return setTimeout(() => document.querySelector("#scr-trades .desk-x")?.scrollIntoView({ behavior: "smooth" }), 900);
    default: openCmd(); $("cmdOut").insertAdjacentHTML("afterbegin", `<div class="down" style="margin-bottom:6px">Unknown command “${c}”.</div>`);
  }
};
const FK = { F1: "markets", F2: "eval", F3: "valid", F4: "trades", F5: "models", F6: "news", F7: "micro", F8: "alpha", F9: "exec", F10: "lab", F11: "arena", F12: "options" };
document.addEventListener("keydown", (e) => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if (FK[e.key]) { e.preventDefault(); show(FK[e.key]); return; }
  if (e.key === "Escape") { closeCmd(); closeDialog(); }
  if (!typing && e.key === "/") { e.preventDefault(); openCmd(); }
});
window.closeDialog = closeDialog;
// deep link: /#lab-run runs the current lab form (used for demos and screenshots)
async function labRunSoon() { show("lab"); for (let i = 0; i < 50 && !$("lbS"); i++) await new Promise((r) => setTimeout(r, 100)); if ($("lbS")) runLab(); }
if (location.hash === "#lab-run") setTimeout(labRunSoon, 800);
