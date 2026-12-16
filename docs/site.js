/* Tessera website: live prices in the browser + the published research snapshot. */
"use strict";
const $ = (id) => document.getElementById(id);
const CSSV = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const C = { up: CSSV("--up"), down: CSSV("--down"), blue: CSSV("--blue"), t2: CSSV("--text-2"), t3: CSSV("--text-3"), line: CSSV("--line"), line2: CSSV("--line-2"), panel: CSSV("--panel"), bg: CSSV("--bg"), brass: CSSV("--brass") };
const QL = { dir: "Direction", long: "Long bracket", short: "Short bracket", big: "Big move", revert: "Mean reversion", dist: "Return distribution" };
const ML = { logit: "LOGIT", gbm: "GBM", ens: "ENS", evo: "EVO" };
const short = (s) => s.replace(/USDT$/, "");
const pct = (v, d = 1) => (v == null || !isFinite(v) ? "—" : (v * 100).toFixed(d) + "%");
const sgn = (v, d = 2) => (v == null || !isFinite(v) ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(d));
const usd = (v, d = 2) => (v == null ? "—" : (v < 0 ? "−$" : "$") + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const day = (ms) => new Date(ms).toISOString().slice(0, 10);
const fmtPx = (v) => { if (v == null || !isFinite(v)) return "—"; const a = Math.abs(v), d = a >= 100 ? 2 : a >= 1 ? 4 : a >= 0.01 ? 5 : 7;
  return v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); };
const DPR = Math.min(2, window.devicePixelRatio || 1);
function fit(cv) { const r = cv.getBoundingClientRect(), w = r.width, h = +cv.getAttribute("height");
  cv.width = w * DPR; cv.height = h * DPR; cv.style.height = h + "px"; const x = cv.getContext("2d"); x.setTransform(DPR, 0, 0, DPR, 0, 0); return { x, w, h }; }
function tip(html, e) { const t = $("tip"); if (!html) { t.style.display = "none"; return; } t.innerHTML = html; t.style.display = "block";
  t.style.left = Math.min(innerWidth - t.offsetWidth - 8, e.clientX + 14) + "px"; t.style.top = e.clientY + 14 + "px"; }

let SNAP = null;
const S = { sym: "BTCUSDT", tf: "5", quotes: {}, src: null };

// ================================================================ live data (Bybit, falling back to Coinbase)
const CB = { BTCUSDT: "BTC-USD", ETHUSDT: "ETH-USD", SOLUSDT: "SOL-USD", XRPUSDT: "XRP-USD", DOGEUSDT: "DOGE-USD", LINKUSDT: "LINK-USD", AVAXUSDT: "AVAX-USD", LTCUSDT: "LTC-USD" };
const getJSON = async (u) => { const r = await fetch(u); if (!r.ok) throw new Error(r.status); return r.json(); };
const Bybit = {
  name: "Bybit perpetuals",
  async quotes(syms) {
    const d = await getJSON("https://api.bybit.com/v5/market/tickers?category=linear");
    if (d.retCode !== 0) throw new Error(d.retMsg);
    const out = {}; for (const t of d.result.list) if (syms.includes(t.symbol)) out[t.symbol] = { last: +t.lastPrice, chg: +t.price24hPcnt };
    return out;
  },
  async bars(sym, tf) {
    const d = await getJSON(`https://api.bybit.com/v5/market/kline?category=linear&symbol=${sym}&interval=${tf}&limit=400`);
    return d.result.list.map((k) => ({ time: +k[0] / 1000, open: +k[1], high: +k[2], low: +k[3], close: +k[4] })).reverse();
  },
};
const Coinbase = {
  name: "Coinbase spot (USD)",
  async quotes(syms) {
    const out = {};
    await Promise.all(syms.filter((s) => CB[s]).map(async (s) => { const d = await getJSON(`https://api.exchange.coinbase.com/products/${CB[s]}/stats`);
      out[s] = { last: +d.last, chg: +d.last / +d.open - 1 }; }));
    return out;
  },
  async bars(sym, tf) {
    const g = { 5: 300, 60: 3600, 240: 21600 }[tf];
    const d = await getJSON(`https://api.exchange.coinbase.com/products/${CB[sym]}/candles?granularity=${g}`);
    return d.map((k) => ({ time: k[0], low: k[1], high: k[2], open: k[3], close: k[4] })).reverse();
  },
};
async function pollQuotes() {
  const syms = SNAP ? SNAP.symbols : Object.keys(CB);
  for (const src of S.src ? [S.src] : [Bybit, Coinbase]) {
    try { S.quotes = await src.quotes(syms); if (Object.keys(S.quotes).length) { S.src = src; break; } } catch (_) { /* try the next source */ }
  }
  if (!S.src) { $("dWatch").innerHTML = `<div class="muted pad">Couldn't reach a public exchange API from your network. The published results below still work.</div>`; return; }
  if (!S.quotes[S.sym]) S.sym = Object.keys(S.quotes)[0];
  renderWatch();
}
function renderWatch() {
  const val = Object.fromEntries((SNAP?.validation || []).map((v) => [v.symbol, v.validated]));
  const order = SNAP ? SNAP.symbols : Object.keys(CB);
  $("dWatch").innerHTML = order.filter((s) => S.quotes[s]).map((s) => [s, S.quotes[s]]).map(([s, q]) => `<div class="wrow ${s === S.sym ? "on" : ""}" data-s="${s}"><b>${short(s)}${val[s] ? '<i title="validated: skill CI above zero"></i>' : ""}</b>
    <span>${fmtPx(q.last)}</span><span class="${q.chg >= 0 ? "up" : "down"}">${q.chg >= 0 ? "▲" : "▼"}${Math.abs(q.chg * 100).toFixed(2)}%</span></div>`).join("");
  $("dWatch").querySelectorAll(".wrow").forEach((r) => (r.onclick = () => select(r.dataset.s)));
  $("dSrc").textContent = `Live · ${S.src.name} · ◆ validated by the model`;
  const q = S.quotes[S.sym]; if (q) { $("dLast").textContent = fmtPx(q.last); $("dChg").innerHTML = `<span class="${q.chg >= 0 ? "up" : "down"}">${sgn(q.chg * 100)}% 24h</span>`; }
}

// ================================================================ chart
const LC = window.LightweightCharts;
const chart = LC.createChart($("dChart"), { autoSize: true, layout: { background: { type: "solid", color: C.bg }, textColor: C.t2, fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11 },
  grid: { vertLines: { color: "#111827" }, horzLines: { color: "#111827" } }, rightPriceScale: { borderColor: C.line }, timeScale: { borderColor: C.line, timeVisible: true },
  crosshair: { vertLine: { color: "#4b5570", labelBackgroundColor: "#253047" }, horzLine: { color: "#4b5570", labelBackgroundColor: "#253047" } } });
const candles = chart.addCandlestickSeries({ upColor: C.up, downColor: C.down, borderVisible: false, wickUpColor: C.up, wickDownColor: C.down });
async function loadBars() {
  if (!S.src) return;
  const sym = S.sym, tf = S.tf;
  try { const b = await S.src.bars(sym, tf); if (sym !== S.sym || tf !== S.tf) return; candles.setData(b); chart.timeScale().fitContent(); }
  catch (_) { candles.setData([]); }
}
async function refreshLast() {
  if (!S.src) return;
  try { const b = await S.src.bars(S.sym, S.tf); const last = b[b.length - 1]; if (last) candles.update(last); } catch (_) { /* transient */ }
}
$("dTf").querySelectorAll("button").forEach((b) => (b.onclick = () => { S.tf = b.dataset.tf; $("dTf").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); loadBars(); }));
function select(s) {
  S.sym = s; renderWatch(); loadBars();
  $("dSym").textContent = short(s) + (S.src === Coinbase ? " / USD" : " / USDT");
  $("dSub").textContent = (SNAP?.classes?.[s] || "crypto") + (S.src === Coinbase ? " · spot · Coinbase" : " · perpetual · Bybit");
  renderSide();
}

// ================================================================ snapshot → demo side panel
function renderSide() {
  if (!SNAP) return;
  const v = SNAP.validation.find((x) => x.symbol === S.sym);
  $("dRec").innerHTML = v ? `<span class="badge ${v.validated ? "ok" : "no"}">${v.validated ? "VALIDATED" : "NOT VALIDATED"}</span>
    <div class="kv"><span>Bracket skill vs base rates</span><span class="${v.skill >= 0 ? "up" : "down"}">${sgn(v.skill * 100)}%</span></div>
    <div class="kv"><span>90% interval</span><span>${sgn(v.lo * 100)}% to ${sgn(v.hi * 100)}%</span></div>
    <div class="kv"><span>Independent windows</span><span>${(v.n || 0).toLocaleString()}</span></div>
    <p class="note">${v.validated ? "The interval sits clear of zero: the model earned the right to trade this market in strict mode." : "Not enough evidence yet: strict mode won't trade it."}</p>`
    : `<p class="note" style="margin:0">Not in the published universe. The full terminal can forecast any Bybit perpetual on demand (ASK).</p>`;
  const tr = SNAP.trades.list.filter((t) => t.symbol === S.sym).sort((a, b) => a.t_exit - b.t_exit);
  $("dTr").innerHTML = tr.length ? `<table class="mini">${tr.slice(-8).reverse().map((t) => `<tr><td>${day(t.t_exit)}</td><td>${t.side > 0 ? "long" : "short"}</td><td>${t.reason}</td><td class="${t.r >= 0 ? "up" : "down"}">${sgn(t.r)}R</td></tr>`).join("")}</table>
    <p class="note">${tr.length} trade${tr.length > 1 ? "s" : ""}, net ${usd(tr.reduce((a, t) => a + t.pnl, 0))} on a $10,000 paper account.</p>` : `<p class="note" style="margin:0">No strict-mode trades on this market in the snapshot.</p>`;
}

// ================================================================ snapshot → hero + record
function renderSnapshot() {
  const s = SNAP, evo = s.models.evo || s.models[s.primary], L = evo.long;
  document.querySelectorAll(".asof").forEach((e) => (e.textContent = day(s.generated)));
  $("hWin").textContent = (L.n || 0).toLocaleString();
  $("hSkill").textContent = sgn(L.skill_base * 100) + "%";
  $("hCi").textContent = `[${sgn(L.skill_ci[0] * 100)}, ${sgn(L.skill_ci[1] * 100)}]`;
  const prom = s.evolution.lineage.filter((e) => e.event === "promote").length;
  $("hEvo").textContent = s.evolution.tested; $("hProm").textContent = prom;
  $("hDir").textContent = sgn(evo.dir.skill_base * 100, 1) + "%";
  $("hAsOf").textContent = `${s.symbols.length} markets · ${day(s.window.from)} to ${day(s.window.to)} · snapshot ${day(s.generated)}`;

  // skill table
  const ms = Object.keys(s.models), qs = Object.keys(QL);
  $("rTbl").innerHTML = `<tr><th>Question</th>${ms.map((m) => `<th>${ML[m]}</th>`).join("")}</tr>` + qs.map((q) => {
    const best = ms.reduce((a, m) => (s.models[m][q].skill_base > s.models[a][q].skill_base ? m : a), ms[0]);
    return `<tr><td>${QL[q]}</td>${ms.map((m) => { const r = s.models[m][q], sig = r.skill_ci[0] > 0;
      return `<td class="${m === best && sig ? "best" : ""}"><span class="${sig ? "up" : ""}">${sgn(r.skill_base * 100)}%</span><small>[${sgn(r.skill_ci[0] * 100, 1)}, ${sgn(r.skill_ci[1] * 100, 1)}]</small></td>`; }).join("")}</tr>`;
  }).join("");

  // calibration
  const seg = $("rQ"); seg.innerHTML = ["long", "short", "big", "revert", "dir"].map((q) => `<button data-q="${q}" class="${q === "long" ? "on" : ""}">${QL[q]}</button>`).join("");
  seg.querySelectorAll("button").forEach((b) => (b.onclick = () => { seg.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); drawRel(b.dataset.q); }));
  drawRel("long");

  // trades
  const st = s.trades.stats;
  $("rKpi").innerHTML = [["Net P&L", `<span class="${st.net_pnl >= 0 ? "up" : "down"}">${usd(st.net_pnl, 0)}</span>`], ["Trades · win rate", `${st.trades} · ${pct(st.win_rate, 0)}`],
    ["Profit factor", st.profit_factor?.toFixed(2) ?? "—"], ["Max drawdown", usd(st.max_drawdown, 0)]].map(([k, v]) => `<div><small>${k}</small><b>${v}</b></div>`).join("");
  $("rTrNote").textContent = `${st.trades} trades on a $10,000 paper account, after fees and funding (${sgn(st.return_pct, 2)}%). That isn't proof: the confidence interval on the average trade still includes zero, and the terminal says so.`;
  drawEquity();

  // evolution
  $("rEvo").innerHTML = s.evolution.lineage.slice().reverse().map((e) => `<div class="${e.event}">${e.t_ms ? day(e.t_ms) : "start"} · ${e.event.padEnd(7)} ${e.id}${e.change ? " · " + e.change : e.label ? " · " + e.label : ""}${e.delta != null ? " · Δ " + sgn(e.delta, 3) : ""}</div>`).join("");

  // ledger
  $("rHead").textContent = s.ledger.blocks ? s.ledger.head : "starts with the first live bar";
  $("rHeadN").textContent = s.ledger.blocks ? `${s.ledger.blocks.toLocaleString()} blocks · ${day(s.ledger.first_t)} to ${day(s.ledger.last_t)}` : "";
  renderSide();
}

function drawRel(q) {
  $("rQlab").textContent = QL[q].toLowerCase();
  const cv = $("rRel"), { x, w, h } = fit(cv), p = { l: 44, r: 12, t: 10, b: 30 };
  const pts = (SNAP.models.evo || SNAP.models[SNAP.primary])[q].rel_cal || [];
  const hi = Math.min(1, Math.max(0.2, ...pts.map((d) => Math.max(d.p, d.y))) * 1.1);
  const X = (v) => p.l + (v / hi) * (w - p.l - p.r), Y = (v) => h - p.b - (v / hi) * (h - p.t - p.b);
  x.font = "11px IBM Plex Mono, monospace"; x.fillStyle = C.t3; x.strokeStyle = C.line; x.lineWidth = 1;
  for (let i = 0; i <= 4; i++) { const v = (hi * i) / 4; x.beginPath(); x.moveTo(p.l, Y(v)); x.lineTo(w - p.r, Y(v)); x.stroke();
    x.textAlign = "right"; x.fillText(Math.round(v * 100) + "%", p.l - 6, Y(v) + 4); x.textAlign = "center"; x.fillText(Math.round(v * 100) + "%", X(v), h - 10); }
  x.setLineDash([4, 4]); x.strokeStyle = C.t3; x.beginPath(); x.moveTo(X(0), Y(0)); x.lineTo(X(hi), Y(hi)); x.stroke(); x.setLineDash([]);
  x.strokeStyle = C.blue; x.lineWidth = 2; x.beginPath(); pts.forEach((d, i) => (i ? x.lineTo(X(d.p), Y(d.y)) : x.moveTo(X(d.p), Y(d.y)))); x.stroke();
  const nmax = Math.max(...pts.map((d) => d.n), 1);
  for (const d of pts) { const r = 3 + 5 * Math.sqrt(d.n / nmax); x.beginPath(); x.arc(X(d.p), Y(d.y), r + 2, 0, 7); x.fillStyle = C.panel; x.fill();
    x.beginPath(); x.arc(X(d.p), Y(d.y), r, 0, 7); x.fillStyle = C.blue; x.fill(); }
  cv.onmousemove = (e) => { const b = cv.getBoundingClientRect(), mx = e.clientX - b.left, my = e.clientY - b.top;
    const d = pts.find((d) => Math.hypot(X(d.p) - mx, Y(d.y) - my) < 12);
    tip(d && `forecast <b>${pct(d.p)}</b><br>happened <b>${pct(d.y)}</b><br>forecasts <b>${d.n.toLocaleString()}</b>`, e); };
  cv.onmouseleave = () => tip(null);
}

function drawEquity() {
  const cv = $("rEq"), { x, w, h } = fit(cv), eq = SNAP.trades.equity, p = { l: 56, r: 10, t: 10, b: 26 };
  if (!eq.length) return;
  const t0 = eq[0][0], t1 = eq[eq.length - 1][0], vs = eq.map((e) => e[1]), lo = Math.min(...vs, 10000) - 20, hi = Math.max(...vs, 10000) + 20;
  const X = (t) => p.l + ((t - t0) / (t1 - t0 || 1)) * (w - p.l - p.r), Y = (v) => h - p.b - ((v - lo) / (hi - lo)) * (h - p.t - p.b);
  x.font = "11px IBM Plex Mono, monospace"; x.fillStyle = C.t3; x.strokeStyle = C.line;
  for (let i = 0; i <= 3; i++) { const v = lo + ((hi - lo) * i) / 3; x.beginPath(); x.moveTo(p.l, Y(v)); x.lineTo(w - p.r, Y(v)); x.stroke(); x.textAlign = "right"; x.fillText("$" + Math.round(v).toLocaleString(), p.l - 6, Y(v) + 4); }
  x.textAlign = "center"; for (let i = 0; i <= 3; i++) { const t = t0 + ((t1 - t0) * i) / 3; x.fillText(day(t).slice(5), X(t), h - 6); }
  x.setLineDash([4, 4]); x.strokeStyle = C.t3; x.beginPath(); x.moveTo(p.l, Y(10000)); x.lineTo(w - p.r, Y(10000)); x.stroke(); x.setLineDash([]);
  const g = x.createLinearGradient(0, p.t, 0, h - p.b); g.addColorStop(0, "rgba(79,139,224,.22)"); g.addColorStop(1, "rgba(79,139,224,0)");
  x.beginPath(); eq.forEach((e, i) => (i ? x.lineTo(X(e[0]), Y(e[1])) : x.moveTo(X(e[0]), Y(e[1])))); x.lineTo(X(t1), h - p.b); x.lineTo(X(t0), h - p.b); x.fillStyle = g; x.fill();
  x.strokeStyle = C.blue; x.lineWidth = 2; x.beginPath(); eq.forEach((e, i) => (i ? x.lineTo(X(e[0]), Y(e[1])) : x.moveTo(X(e[0]), Y(e[1])))); x.stroke();
  cv.onmousemove = (e) => { const b = cv.getBoundingClientRect(), t = t0 + ((e.clientX - b.left - p.l) / (w - p.l - p.r)) * (t1 - t0);
    let k = 0; for (let i = 0; i < eq.length; i++) if (Math.abs(eq[i][0] - t) < Math.abs(eq[k][0] - t)) k = i;
    tip(`${day(eq[k][0])}<br>equity <b>${usd(eq[k][1])}</b>`, e); };
  cv.onmouseleave = () => tip(null);
}

// ================================================================ tour
const TOUR = [
  ["terminal", "Markets", "Live chart, watchlist and the model's six answers for the selected market, with the paper account and order book."],
  ["eval", "Evaluation", "Every model scored against base rates on independent windows: skill with confidence intervals, calibration, probes and baselines."],
  ["valid", "Validation", "A market is traded only when its skill interval clears zero. Skill by hour, session, regime and event, plus drift detection."],
  ["models", "Models", "The self-improvement loop: challengers in shadow, promotions only on corrected statistical wins, feature importance."],
  ["micro", "Microstructure", "Five exchanges streamed live: who moves first, consolidated best prices, the queue model and order-flow statistics."],
  ["options", "Options desk", "A live volatility surface from 1,000+ Deribit options: an SVI smile per expiry, the 25-delta desk grid, term structure, static-arbitrage checks and the market-implied distribution."],
  ["exec", "Execution", "The pre-trade risk gateway every order passes, smart order routing across live books, Almgren–Chriss schedules and a C++ order book benchmark."],
  ["lab", "Strategy lab", "Backtests judged like a risk committee would: deflated Sharpe, probability of overfitting, walk-forward and capacity."],
  ["arena", "Forecast arena", "The same scoring applied to weather services and prediction-market crowds."],
];
$("tCh").innerHTML = TOUR.map(([k, t], i) => `<button data-i="${i}" class="${i ? "" : "on"}">${t}</button>`).join("");
$("tCh").querySelectorAll("button").forEach((b) => (b.onclick = () => { const [k, t, c] = TOUR[+b.dataset.i];
  $("tImg").src = `img/${k}.png`; $("tImg").alt = `Tessera ${t} screen`; $("tCap").textContent = c; $("tCh").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); }));
$("tCap").textContent = TOUR[0][2];

// ================================================================ video chapters
const CHAPTERS = [["Markets", 0.5], ["Ask any market", 24.7], ["Evaluation", 34.6], ["Validation", 50.8], ["Trades & risk", 61.7], ["Self-improvement", 72.0],
  ["Microstructure", 82.4], ["Strategy lab", 94.6], ["Execution", 107.1], ["Forecast arena", 117.4], ["Exchange simulator", 127.1]];
(function videoChapters() {
  const v = $("vid"), ol = $("vCh"); if (!v) return;
  const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  ol.innerHTML = CHAPTERS.map(([n, t], i) => `<li data-i="${i}">${n}<span>${mmss(t)}</span></li>`).join("");
  ol.querySelectorAll("li").forEach((li) => (li.onclick = () => { v.currentTime = CHAPTERS[+li.dataset.i][1]; v.play().catch(() => {}); }));
  const mark = () => { let k = 0; CHAPTERS.forEach(([, t], i) => { if (v.currentTime + 0.05 >= t) k = i; });
    ol.querySelectorAll("li").forEach((li, i) => li.classList.toggle("on", i === k)); };
  v.addEventListener("timeupdate", mark); v.addEventListener("seeked", mark); mark();
})();

// ================================================================ download: highlight this computer's installer
(async function pickInstaller() {
  const ua = navigator.userAgent, plat = navigator.userAgentData?.platform || navigator.platform || "";
  let os = /Android/i.test(ua) ? "android" : /iPhone|iPad|iPod/i.test(ua) || (/Mac/i.test(plat) && navigator.maxTouchPoints > 1) ? "ios"
    : /Win/i.test(plat) || /Windows/i.test(ua) ? "win" : /Mac/i.test(plat) || /Mac OS X/i.test(ua) ? "mac" : null;
  if (os === "mac") {
    os = "mac-arm";                                       // Apple Silicon unless the browser says otherwise
    try { const h = await navigator.userAgentData?.getHighEntropyValues?.(["architecture"]); if (h?.architecture === "x86") os = "mac-intel"; } catch (_) { /* keep default */ }
  }
  document.querySelector(`.dlc[data-os="${os}"]`)?.classList.add("mine");
  if (os === "win") document.querySelector(".oneline")?.classList.add("win-first");
})();
document.querySelectorAll(".copy").forEach((b) => (b.onclick = async () => {
  try { await navigator.clipboard.writeText(b.previousElementSibling.textContent.trim()); b.textContent = "Copied"; setTimeout(() => (b.textContent = "Copy"), 1600); } catch (_) { /* select manually */ }
}));

// ================================================================ boot
(async function boot() {
  try { SNAP = await getJSON("data/snapshot.json"); renderSnapshot(); } catch (e) { $("hAsOf").textContent = "Snapshot unavailable."; }
  await pollQuotes(); select(S.sym);
  setInterval(pollQuotes, 5000); setInterval(refreshLast, 15000);
  addEventListener("resize", () => { if (SNAP) { drawEquity(); drawRel(document.querySelector("#rQ .on")?.dataset.q || "long"); } });
})();

// Hosted live terminal: the link lives in live.json (it changes when the host restarts); show it only when it answers.
(async () => {
  const tag = document.getElementById("ltTag"), btn = document.getElementById("ltBtn"), sub = document.getElementById("ltSub");
  if (!tag) return;
  const off = (why) => { tag.textContent = "offline right now"; sub.textContent = why + " Download the app below for the same terminal on your own computer."; };
  try {
    const cfg = await (await fetch("live.json?" + Date.now(), { cache: "no-store" })).json();
    if (!cfg.url) return off("The hosted terminal isn't running at the moment.");
    const ctl = new AbortController(); setTimeout(() => ctl.abort(), 8000);
    await fetch(cfg.url.replace(/\/$/, "") + "/api/auth/me", { mode: "no-cors", signal: ctl.signal, cache: "no-store" });
    btn.href = cfg.url; btn.hidden = false; tag.textContent = "live"; tag.classList.add("on");
    const nav = document.getElementById("ltNav"); if (nav) { nav.href = cfg.url; nav.hidden = false; }
  } catch (_) { off("The hosted terminal runs on the developer's machine and isn't reachable right now."); }
})();
