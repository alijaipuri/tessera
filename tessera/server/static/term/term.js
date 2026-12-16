/* Tessera Terminal: live markets + forecast harness. */
"use strict";
const $ = (id) => document.getElementById(id);
const apx = async (p, opt) => { const r = await fetch("/api/x/" + p, opt); if (!r.ok) { let m = await r.text(); try { m = JSON.parse(m).detail || m; } catch (_) {} throw new Error(m || r.status); } return r.json(); };
const api = async (p, opt) => { const r = await fetch("/api/t/" + p, opt); if (!r.ok) throw new Error((await r.text()) || r.status); return r.json(); };
const LC = window.LightweightCharts;
const TF = [["1", "1m"], ["5", "5m"], ["15", "15m"], ["60", "1h"], ["240", "4h"]];
const TF_MS = { 1: 60e3, 5: 300e3, 15: 900e3, 60: 3600e3, 240: 14400e3 };
const QL = { dir: "Direction", long: "Long bracket", short: "Short bracket", big: "Big move", revert: "Mean reversion", dist: "Return distribution" };
const pct = (v, d = 1) => (v == null || !isFinite(v) ? "—" : (v * 100).toFixed(d) + "%");
const sgn = (v, d = 2) => (v == null || !isFinite(v) ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(d));
const usd = (v, d = 2) => (v == null || !isFinite(v) ? "—" : (v < 0 ? "−$" : "$") + Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));
const chg = (v) => `<span class="${v >= 0 ? "up" : "down"}">${v >= 0 ? "▲" : "▼"} ${Math.abs(v * 100).toFixed(2)}%</span>`;
const utc = (ms, sec = false) => new Date(ms).toISOString().slice(sec ? 5 : 11, sec ? 19 : 16).replace("T", " ");
const fmtQty = (q) => (q == null ? "—" : q >= 1e6 ? fmtBig(q) : q >= 1000 ? Math.round(q).toLocaleString() : q >= 1 ? +q.toFixed(2) + "" : +q.toPrecision(3) + "");
const short = (s) => s.replace(/USDT$/, "");
const HUES = [205, 25, 165, 280, 45, 330, 120, 10, 190, 60, 300, 230];
const logoColor = () => "none";
const logo = (s) => `<span class="logo">${short(s).slice(0, 4)}</span>`;

const S = { sym: localStorage.tfSym || "BTCUSDT", tf: localStorage.tfTf || "5", state: null, quotes: {}, card: null, screen: "markets",
  ind: JSON.parse(localStorage.tfInd || '{"vol":true,"ema20":true,"ema50":true,"ema200":false,"sma50":false,"bb":false,"vwap":true}'),
  sub: localStorage.tfSub || "rsi", showLvl: true, showMk: true, bl: "dec", prev: {} };

// ================================================================ header
setInterval(() => ($("clock").textContent = new Date().toISOString().slice(11, 19) + " UTC"), 1000);
document.querySelectorAll(".nav button").forEach((b) => (b.onclick = () => show(b.dataset.scr)));
function show(scr) {
  S.screen = scr; hideTip();
  document.querySelectorAll(".nav button").forEach((x) => x.classList.toggle("on", x.dataset.scr === scr));
  document.querySelectorAll(".screen").forEach((x) => x.classList.toggle("on", x.id === "scr-" + scr));
  history.replaceState(null, "", scr === "markets" ? "/" : "#" + scr);
  (({ eval: renderEval, valid: renderValid, trades: renderTrades, log: renderLog })[scr] || window.SCREENS?.[scr])?.();
  window.onScreen?.(scr);
  if (scr === "markets") requestAnimationFrame(() => { mainChart?.timeScale(); renderMap(); });
}
$("primarySeg").onclick = (e) => e.target.dataset.m && control({ primary: e.target.dataset.m });
$("modeSw").onclick = () => control({ mode: S.state?.config.mode === "explore" ? "strict" : "explore" });
$("killBtn").onclick = () => { const on = !S.state?.killed; if (!on || confirm("Engage the kill switch? Open positions are closed, AUTO-TRADE is switched off, venue orders are cancelled, and no new trades are opened.")) control({ kill: on }); };
async function control(body) {
  try { S.state = await api("control", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }); renderHeader(); loadSignal(); } catch (e) { console.error(e); }
}
function renderHeader() {
  const st = S.state; if (!st) return;
  const v = $("venue"), live = st.ready && st.status === "live";
  v.className = "pill " + (live ? "live" : st.status === "error" || !st.ready ? "err" : "");
  $("venueTxt").textContent = !st.ready ? "Harness not built" : live ? `LIVE · ${st.auto ? "AUTO · " + st.venue : "paper"} · run ${st.run} · ${utc(st.last_bar)}${st.training ? " · training" : ""}` : st.status;
  v.title = st.error || "";
  if (!st.ready) return;
  document.querySelectorAll("#primarySeg button").forEach((b) => b.classList.toggle("on", b.dataset.m === st.config.primary));
  $("modeSw").classList.toggle("on", st.config.mode === "explore");
  $("killBtn").classList.toggle("on", st.killed); $("killBtn").textContent = st.killed ? "KILLED" : "KILL";
}

// ================================================================ quotes, tape, watchlist, map
async function pollQuotes() {
  try {
    const q = await api("quotes");
    S.map = q.map;
    for (const t of q.watch) { S.prev[t.symbol] = S.quotes[t.symbol]?.last; S.quotes[t.symbol] = t; }
    for (const t of q.map) if (!S.quotes[t.symbol]) S.quotes[t.symbol] = t;
    renderTape(q.watch); renderWatch(q.watch); renderInst(); if (S.screen === "markets") renderMap();
  } catch (e) { console.error(e); }
}
function renderTape(w) {
  const one = w.map((t) => `<span class="t" data-s="${t.symbol}"><b>${short(t.symbol)}</b><span class="num">${fmtPx(t.last)}</span> ${chg(t.chg24)}</span>`).join("");
  const el = $("tape"); if (!el.dataset.n || el.dataset.n !== String(w.length)) { el.innerHTML = one + one; el.dataset.n = w.length; }
  else { const spans = el.querySelectorAll(".t"); w.forEach((t, i) => { for (const k of [i, i + w.length]) if (spans[k]) spans[k].innerHTML = `<b>${short(t.symbol)}</b><span class="num">${fmtPx(t.last)}</span> ${chg(t.chg24)}`; }); }
  el.querySelectorAll(".t").forEach((s) => (s.onclick = () => select(s.dataset.s)));
}
function renderWatch(w) {
  const val = S.state?.validated || {}, cls = S.state?.classes || {};
  $("wlCount").innerHTML = `${w.length} instruments · <span class="vdot" style="margin:0 4px 0 2px"></span>validated`;
  $("wl").innerHTML = w.map((t) => {
    const p = S.prev[t.symbol], fl = p && p !== t.last ? (t.last > p ? "flash-up" : "flash-down") : "";
    return `<tr data-s="${t.symbol}" class="${t.symbol === S.sym ? "sel" : ""}"><td><div class="sym">${logo(t.symbol)}<div><div class="nm">${short(t.symbol)}${val[t.symbol] ? '<span class="vdot" title="Validated: bracket skill CI above zero"></span>' : ""}</div><div class="cl">${(cls[t.symbol] || "crypto").toUpperCase()} · PERP</div></div></div></td>
      <td class="num ${fl}">${fmtPx(t.last)}</td><td class="chg">${chg(t.chg24)}</td></tr>`;
  }).join("");
  $("wl").querySelectorAll("tr").forEach((r) => (r.onclick = () => select(r.dataset.s)));
}
const treemap = new Treemap($("map"), (s) => select(s));
function renderMap() { if (S.map) treemap.set(S.map.map((t) => ({ sym: t.symbol, label: short(t.symbol), w: t.turnover24, chg: t.chg24, last: t.last }))); }
function renderInst() {
  const t = S.quotes[S.sym]; if (!t) return;
  $("iLogo").outerHTML = `<span class="logo" id="iLogo">${short(S.sym).slice(0, 4)}</span>`;
  $("iSym").textContent = short(S.sym) + " / USDT";
  $("iSub").textContent = `${(S.state?.classes?.[S.sym] || "crypto")} · perpetual · ${window.DATA_VENUE || "Bybit"}`;
  $("iLast").textContent = fmtPx(t.last); $("iLast").className = "big " + (t.chg24 >= 0 ? "up" : "down");
  const abs = t.last - t.last / (1 + t.chg24);
  $("iChg").innerHTML = `<span class="${t.chg24 >= 0 ? "up" : "down"}">${t.chg24 >= 0 ? "+" : "−"}${fmtPx(Math.abs(abs))} (${(t.chg24 * 100).toFixed(2)}%)</span>`;
  $("sH").textContent = fmtPx(t.high24); $("sL").textContent = fmtPx(t.low24); $("sT").textContent = "$" + fmtBig(t.turnover24);
  $("sO").textContent = "$" + fmtBig(t.oi_value); $("sF").innerHTML = `<span class="${t.funding >= 0 ? "up" : "down"}">${(t.funding * 100).toFixed(4)}%</span>`;
  document.title = `${short(S.sym)} ${fmtPx(t.last)} · Tessera`;
}
function select(s) {
  if (s === S.sym) return; S.sym = s; localStorage.tfSym = s;
  document.querySelectorAll("#wl tr").forEach((r) => r.classList.toggle("sel", r.dataset.s === s));
  renderInst(); loadChart(); loadSignal(); pollBook(); if (S.bl === "tape") renderBlotter();
}

// ================================================================ chart
const chartOpts = {
  autoSize: true,
  layout: { background: { type: "solid", color: CV("--panel") }, textColor: CV("--text-2"), fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11 },
  grid: { vertLines: { color: "#131b2b" }, horzLines: { color: "#131b2b" } },
  rightPriceScale: { borderColor: CV("--line") }, timeScale: { borderColor: CV("--line"), timeVisible: true, secondsVisible: false, rightOffset: 6 },
  crosshair: { mode: LC.CrosshairMode.Normal, vertLine: { color: "#4b5570", labelBackgroundColor: "#253047" }, horzLine: { color: "#4b5570", labelBackgroundColor: "#253047" } },
};
const mainChart = LC.createChart($("chart"), chartOpts);
const candles = mainChart.addCandlestickSeries({ upColor: COL.up, downColor: COL.down, borderVisible: false, wickUpColor: COL.up, wickDownColor: COL.down });
candles.priceScale().applyOptions({ scaleMargins: { top: 0.06, bottom: 0.2 } });
const volS = mainChart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
mainChart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
const IND = {
  ema20: { label: "EMA 20", color: "#b8975e" }, ema50: { label: "EMA 50", color: "#4f8be0" }, ema200: { label: "EMA 200", color: "#9b86c9" },
  sma50: { label: "SMA 50", color: "#c97a4a" }, vwap: { label: "VWAP (daily)", color: "#d8d2c4", dash: true }, bb: { label: "Bollinger 20, 2σ", color: "#6f7486" },
};
const lineSeries = {};
for (const [k, v] of Object.entries(IND)) {
  const mk = () => mainChart.addLineSeries({ color: v.color, lineWidth: k === "bb" ? 1 : 1.5, lineStyle: v.dash ? LC.LineStyle.Dashed : LC.LineStyle.Solid, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
  lineSeries[k] = k === "bb" ? [mk(), mk(), mk()] : [mk()];
}
const subChart = LC.createChart($("subchart"), { ...chartOpts, layout: { ...chartOpts.layout, attributionLogo: false }, timeScale: { ...chartOpts.timeScale, visible: false }, rightPriceScale: { ...chartOpts.rightPriceScale, minimumWidth: 70 } });
mainChart.applyOptions({ rightPriceScale: { minimumWidth: 70 } });
const subS = { rsi: subChart.addLineSeries({ color: "#9b86c9", lineWidth: 1.5, priceLineVisible: false }),
  macd: subChart.addLineSeries({ color: "#4f8be0", lineWidth: 1.5, priceLineVisible: false }), sig: subChart.addLineSeries({ color: "#c97a4a", lineWidth: 1.5, priceLineVisible: false }),
  hist: subChart.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false }) };
let syncing = false;
mainChart.timeScale().subscribeVisibleLogicalRangeChange((r) => { if (!syncing && r) { syncing = true; subChart.timeScale().setVisibleLogicalRange(r); syncing = false; } });
subChart.timeScale().subscribeVisibleLogicalRangeChange((r) => { if (!syncing && r) { syncing = true; mainChart.timeScale().setVisibleLogicalRange(r); syncing = false; } });

// indicators
const emaA = (v, n) => { const a = 2 / (n + 1), o = []; let e = v[0]; for (const x of v) { e = a * x + (1 - a) * e; o.push(e); } return o; };
const smaA = (v, n) => v.map((_, i) => (i < n - 1 ? null : v.slice(i - n + 1, i + 1).reduce((a, b) => a + b, 0) / n));
function bbA(v, n = 20, k = 2) { const m = smaA(v, n); return [m, ...[1, -1].map((s) => v.map((_, i) => { if (i < n - 1) return null; const w = v.slice(i - n + 1, i + 1), mu = m[i]; return mu + s * k * Math.sqrt(w.reduce((a, b) => a + (b - mu) ** 2, 0) / n); }))]; }
function vwapA(b) { let pv = 0, vv = 0, day = -1; return b.map((x) => { const d = Math.floor(x[0] / 864e5); if (d !== day) { day = d; pv = 0; vv = 0; } const tp = (x[2] + x[3] + x[4]) / 3; pv += tp * x[5]; vv += x[5]; return vv ? pv / vv : tp; }); }
function rsiA(c, n = 14) { let au = 0, ad = 0; return c.map((x, i) => { if (!i) return null; const d = x - c[i - 1]; au = (au * (n - 1) + Math.max(d, 0)) / n; ad = (ad * (n - 1) + Math.max(-d, 0)) / n; return i < n ? null : 100 - 100 / (1 + au / Math.max(ad, 1e-12)); }); }
function macdA(c) { const m = emaA(c, 12).map((x, i) => x - emaA(c, 26)[i]); const s = emaA(m, 9); return [m, s, m.map((x, i) => x - s[i])]; }

let bars = [];
async function loadChart() {
  const sym = S.sym, tf = S.tf;
  document.querySelectorAll("#tfs .tbtn").forEach((b) => b.classList.toggle("on", b.dataset.tf === tf));
  try {
    const d = await api(`candles?symbol=${sym}&tf=${tf}&limit=700`);
    if (sym !== S.sym || tf !== S.tf) return;
    bars = d.bars;
    const last = bars[bars.length - 1]?.[4] || 1, prec = last >= 1000 ? 2 : last >= 10 ? 3 : last >= 1 ? 4 : last >= 0.01 ? 5 : 7;
    candles.applyOptions({ priceFormat: { type: "price", precision: prec, minMove: Math.pow(10, -prec) } });
    paintSeries(true); loadMarkers();
    $("barInfo").textContent = `${bars.length} bars · ${window.DATA_VENUE || "Bybit"} ${TF.find((x) => x[0] === tf)[1]}`;
  } catch (e) { console.error(e); }
}
function paintSeries(fit) {
  const T = (b) => b[0] / 1000, c = bars.map((b) => b[4]);
  candles.setData(bars.map((b) => ({ time: T(b), open: b[1], high: b[2], low: b[3], close: b[4] })));
  volS.setData(S.ind.vol ? bars.map((b) => ({ time: T(b), value: b[5], color: b[4] >= b[1] ? "rgba(47,158,128,.32)" : "rgba(212,88,79,.32)" })) : []);
  const ser = (vals) => vals.map((v, i) => (v == null ? { time: T(bars[i]) } : { time: T(bars[i]), value: v }));
  const calc = { ema20: () => [emaA(c, 20)], ema50: () => [emaA(c, 50)], ema200: () => [emaA(c, 200)], sma50: () => [smaA(c, 50)], vwap: () => [vwapA(bars)], bb: () => bbA(c) };
  for (const k in IND) { const on = S.ind[k] && bars.length; const vals = on ? calc[k]() : []; lineSeries[k].forEach((s, j) => s.setData(on ? ser(vals[j]) : [])); }
  $("subchart").classList.toggle("hidden", S.sub === "none");
  subS.rsi.setData(S.sub === "rsi" ? ser(rsiA(c)) : []);
  if (S.sub === "macd") { const [m, s, hh] = macdA(c); subS.macd.setData(ser(m)); subS.sig.setData(ser(s)); subS.hist.setData(hh.map((v, i) => ({ time: T(bars[i]), value: v, color: v >= 0 ? "rgba(47,158,128,.5)" : "rgba(212,88,79,.5)" }))); }
  else { subS.macd.setData([]); subS.sig.setData([]); subS.hist.setData([]); }
  if (fit) mainChart.timeScale().setVisibleLogicalRange({ from: Math.max(0, bars.length - 160), to: bars.length + 6 });
  renderLegend();
}
function renderLegend(b) {
  b = b || bars[bars.length - 1]; if (!b) return;
  const on = Object.entries(IND).filter(([k]) => S.ind[k]).map(([k, v]) => `<span><i style="background:${v.color}"></i>${v.label}</span>`).join("");
  const c = b[4] >= b[1] ? "up" : "down";
  $("ohlc").innerHTML = `<div class="row"><b style="color:var(--text)">${short(S.sym)} · ${TF.find((x) => x[0] === S.tf)[1]}</b>
    <span>O <span class="num ${c}">${fmtPx(b[1])}</span></span><span>H <span class="num ${c}">${fmtPx(b[2])}</span></span>
    <span>L <span class="num ${c}">${fmtPx(b[3])}</span></span><span>C <span class="num ${c}">${fmtPx(b[4])}</span></span>
    <span>Vol <span class="num">${fmtBig(b[5])}</span></span></div><div class="row">${on}${S.showMk ? '<span style="color:var(--up)">▲</span><span>model long</span><span style="color:var(--down)">▼</span><span>model short</span>' : ""}</div>`;
}
mainChart.subscribeCrosshairMove((p) => { if (!p.time) return renderLegend(); const b = bars.find((x) => x[0] / 1000 === p.time); if (b) renderLegend(b); });
async function refreshLast() {
  if (S.screen !== "markets" || !bars.length) return;
  try {
    const d = await api(`candles?symbol=${S.sym}&tf=${S.tf}&limit=3`);
    for (const b of d.bars) { const i = bars.findIndex((x) => x[0] === b[0]); if (i >= 0) bars[i] = b; else if (b[0] > bars[bars.length - 1][0]) bars.push(b); }
    const b = bars[bars.length - 1];
    candles.update({ time: b[0] / 1000, open: b[1], high: b[2], low: b[3], close: b[4] });
    if (S.ind.vol) volS.update({ time: b[0] / 1000, value: b[5], color: b[4] >= b[1] ? "rgba(47,158,128,.32)" : "rgba(212,88,79,.32)" });
    renderLegend();
  } catch (e) { /* transient */ }
}
// toolbar
$("tfs").innerHTML = TF.map(([k, l]) => `<button class="tbtn" data-tf="${k}">${l}</button>`).join("");
$("tfs").onclick = (e) => { if (e.target.dataset.tf) { S.tf = e.target.dataset.tf; localStorage.tfTf = S.tf; loadChart(); } };
$("indDd").innerHTML = [["vol", "Volume"], ...Object.entries(IND).map(([k, v]) => [k, v.label])].map(([k, l]) => `<label><input type="checkbox" data-k="${k}" ${S.ind[k] ? "checked" : ""}> ${l}</label>`).join("");
$("indBtn").onclick = (e) => { e.stopPropagation(); $("indMenu").classList.toggle("open"); };
document.addEventListener("click", (e) => { if (!$("indMenu").contains(e.target)) $("indMenu").classList.remove("open"); });
$("indDd").onchange = (e) => { S.ind[e.target.dataset.k] = e.target.checked; localStorage.tfInd = JSON.stringify(S.ind); paintSeries(false); };
$("subSeg").onclick = (e) => { if (!e.target.dataset.sub) return; S.sub = e.target.dataset.sub; localStorage.tfSub = S.sub; document.querySelectorAll("#subSeg button").forEach((b) => b.classList.toggle("on", b === e.target)); paintSeries(false); };
document.querySelectorAll("#subSeg button").forEach((b) => b.classList.toggle("on", b.dataset.sub === S.sub));
$("lvlBtn").onclick = () => { S.showLvl = !S.showLvl; $("lvlBtn").classList.toggle("on", S.showLvl); drawLevels(); };
$("mkBtn").onclick = () => { S.showMk = !S.showMk; $("mkBtn").classList.toggle("on", S.showMk); loadMarkers(); renderLegend(); };

// markers + bracket levels
let priceLines = [];
async function loadMarkers() {
  if (!S.state?.ready || !S.showMk) { candles.setMarkers([]); return; }
  try {
    const m = await api("markers?symbol=" + S.sym), tfms = TF_MS[S.tf], snap = (t) => Math.floor(t / tfms) * tfms / 1000;
    const first = bars.length ? bars[0][0] / 1000 : 0, mk = [];
    for (const d of m.decisions) { const t = snap(d.t); if (t < first) continue;
      mk.push({ time: t, position: d.side > 0 ? "belowBar" : "aboveBar", color: d.explore ? COL.warn : d.side > 0 ? COL.up : COL.down, shape: d.side > 0 ? "arrowUp" : "arrowDown", text: `${d.explore ? "EXP " : ""}${d.side > 0 ? "L" : "S"} ${sgn(d.ev)}R` }); }
    for (const t of m.trades) { const tt = snap(t.t_exit); if (tt < first) continue;
      mk.push({ time: tt, position: "inBar", color: t.r >= 0 ? COL.up : COL.down, shape: "circle", text: `${t.reason} ${sgn(t.r)}R` }); }
    mk.sort((a, b) => a.time - b.time); candles.setMarkers(mk); S.pos = m.position; drawLevels();
  } catch (e) { console.error(e); }
}
function drawLevels() {
  priceLines.forEach((l) => candles.removePriceLine(l)); priceLines = [];
  const add = (price, color, title, style) => priceLines.push(candles.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title }));
  if (S.pos) { const p = S.pos; add(p.entry, "#d8d2c4", `${p.side > 0 ? "LONG" : "SHORT"} entry`, LC.LineStyle.Solid); add(p.stop, COL.down, "stop", LC.LineStyle.Solid); add(p.target, COL.up, "target", LC.LineStyle.Solid); }
  else if (S.showLvl && S.card && S.card.levels) { const L = S.card.levels;
    add(L.long.target, rgba(COL.up, 0.8), "L tgt", LC.LineStyle.Dashed); add(L.long.stop, rgba(COL.down, 0.8), "L stop", LC.LineStyle.Dashed);
    add(L.short.target, rgba(COL.down, 0.55), "S tgt", LC.LineStyle.Dotted); add(L.short.stop, rgba(COL.up, 0.55), "S stop", LC.LineStyle.Dotted); }
}

// ================================================================ signal card + account
async function loadSignal() {
  if (!S.state?.ready) { $("signal").innerHTML = `<div class="empty">${S.state?.error || "Harness not loaded"}</div>`; return; }
  if (!S.state.universe.includes(S.sym)) { $("signal").innerHTML = `<div class="empty">${short(S.sym)} isn't in the harness universe.<br>Pick a watchlist symbol to see the model's forecast.</div>`; S.card = null; drawLevels(); $("sigBadge").innerHTML = ""; return; }
  try { S.card = await api("forecast?symbol=" + S.sym); renderSignal(); drawLevels(); } catch (e) { $("signal").innerHTML = `<div class="empty">${e.message}</div>`; }
}
function renderSignal() {
  const c = S.card, m = c.primary, mc = MC[m], M = c.models[m], minEdge = S.state.config.min_edge_r;
  $("sigBadge").innerHTML = `<span class="vbadge ${c.validated ? "ok" : ""}">${c.validated ? "VALIDATED" : "NOT VALIDATED"}</span><span class="vbadge" style="color:${mc};border-color:${mc}">${MLBL[m]}</span>`;
  const act = { 1: ["LONG", "long"], [-1]: ["SHORT", "short"], 2: ["EXPLORE LONG", "exp"], [-2]: ["EXPLORE SHORT", "exp"] }[c.decision] || ["PASS", "pass"];
  const evBar = (v) => { const x = Math.max(-1, Math.min(1, v)); return `<div class="evbar"><span style="left:${x >= 0 ? 50 : 50 + x * 50}%;width:${Math.abs(x) * 50}%;background:${v >= 0 ? COL.up : COL.down}"></span><i class="th" style="left:${50 + minEdge * 50}%"></i></div>`; };
  let h = `<div class="sig-top"><div class="sig-dec"><span class="tag ${act[1]}">${act[0]}</span><span class="dim" style="font-weight:400;font-size:11px">bar ${utc(c.t)} UTC · horizon 1h · ${c.mode}</span></div>
    <div class="sig-reason">${c.decision ? "All gates passed" : "Blocked: " + (c.reason || "—")}${c.drift_paused ? " · drift pause" : ""}${c.killed ? " · KILL SWITCH" : ""}</div>
    <div class="sig-ctx">${c.regime ? `<span class="chip">${c.regime}</span>` : ""}${(c.events || []).map((e) => `<span class="chip ev">${e}</span>`).join("")}${c.funding_bp != null ? `<span class="chip">funding ${sgn(c.funding_bp, 2)}bp</span>` : ""}${m === "evo" && c.evo_champion ? `<span class="chip" title="current champion of the self-improvement loop">champion: ${c.evo_champion}</span>` : ""}</div>
    <div class="evrow"><span>EV long</span>${evBar(c.ev[0])}<span class="num ${c.ev[0] >= 0 ? "up" : "down"}" style="text-align:right">${sgn(c.ev[0])}R</span></div>
    <div class="evrow"><span>EV&nbsp;short</span>${evBar(c.ev[1])}<span class="num ${c.ev[1] >= 0 ? "up" : "down"}" style="text-align:right">${sgn(c.ev[1])}R</span></div>
    <div class="evrow dim" style="margin-top:4px"><span></span><span style="font-size:10px">EV after fees & slippage · <span style="color:var(--warn)">|</span> = ${minEdge.toFixed(2)}R threshold</span><span></span></div></div>
    <div class="qleg"><span><i style="background:${mc}"></i>calibrated</span><span><i style="background:transparent;border:1.5px solid var(--text)"></i>raw model</span><span><i style="background:var(--m-base)"></i>base rate</span><span class="dim">w = weight on model</span></div>`;
  for (const q of ["dir", "big", "revert"]) {
    const cal = M[q].cal[1], raw = M[q].raw[1], base = c.base[q][1], lbl = { dir: "P(up, 1h)", big: "P(|z| > 1.5)", revert: "P(hit EMA20)" }[q];
    h += `<div class="qrow"><div class="qh"><span>${QL[q]} · <span class="dim">${lbl}</span></span><span style="white-space:nowrap"><b class="num">${pct(cal)}</b> <span class="dim num">base ${pct(base)}</span></span></div>
      <div class="pbar"><span style="width:${cal * 100}%;background:${mc}"></span><i class="mk" style="left:${base * 100}%;background:var(--m-base)"></i><i class="mk" style="left:${raw * 100}%;background:transparent;box-shadow:0 0 0 1.5px var(--text)"></i></div></div>`;
  }
  for (const q of ["long", "short"]) {
    const P = M[q].cal, B = c.base[q];
    h += `<div class="qrow"><div class="qh"><span>${QL[q]} · <span class="dim">stop / time-out / target</span></span><span><b class="num">${pct(P[2])}</b> <span class="dim num">target · base ${pct(B[2])}</span></span></div>
      <div class="stack" title="stop ${pct(P[0])} · time ${pct(P[1])} · target ${pct(P[2])}"><span style="width:${P[0] * 100}%;background:${COL.down}"></span><span style="width:${P[1] * 100}%;background:#3a4660"></span><span style="width:${P[2] * 100}%;background:${COL.up}"></span></div>
      <div class="qh dim" style="margin-top:3px;font-size:10px"><span>stop ${pct(P[0])} · time ${pct(P[1])}</span><span>w ${M[q].w.toFixed(2)}</span></div></div>`;
  }
  const D = M.dist.cal, DB = c.base.dist, mx = Math.max(...D, ...DB);
  h += `<div class="qrow"><div class="qh"><span>${QL.dist} · <span class="dim">z of 1h return</span></span><span class="dim">w ${M.dist.w.toFixed(2)}</span></div>
    <div class="dist">${D.map((v, i) => `<div style="height:${(v / mx) * 100}%;background:${mc}" title="${c.classes.dist[i]}: ${pct(v)} (base ${pct(DB[i])})"><i style="bottom:${((DB[i] - v) / mx) * 34}px"></i></div>`).join("")}</div>
    <div class="qh dim" style="font-size:10px;margin-top:2px"><span>&lt; −1.5σ</span><span>−0.5…0.5σ</span><span>&gt; 1.5σ</span></div></div>`;
  h += `<div class="qrow dim" style="font-size:10.5px">Second opinions · ` + Object.keys(c.models).filter((o) => o !== m).map((o) => `${MLBL[o]}: P(tgt) L ${pct(c.models[o].long.cal[2])} · S ${pct(c.models[o].short.cal[2])}`).join(" · ") + `</div>`;
  $("signal").innerHTML = h;
}
function renderAcct() {
  const a = S.state?.account; if (!a) { $("acct").innerHTML = ""; return; }
  const ret = a.equity / a.equity0 - 1;
  $("acct").innerHTML = `<div><div class="k">Equity</div><div class="v">${usd(a.equity)}</div></div>
    <div><div class="k">Return</div><div class="v ${ret >= 0 ? "up" : "down"}">${sgn(ret * 100, 2)}%</div></div>
    <div><div class="k">Day P&amp;L</div><div class="v ${a.day_pnl >= 0 ? "up" : "down"}">${usd(a.day_pnl)}</div></div>
    <div><div class="k">Realised</div><div class="v ${a.realised >= 0 ? "up" : "down"}">${usd(a.realised)}</div></div>
    <div><div class="k">Open risk</div><div class="v">${usd(a.open_risk)} <span class="dim" style="font-size:10px">${a.positions} pos</span></div></div>
    <div><div class="k">Trades · win rate</div><div class="v">${a.trades} <span class="dim" style="font-size:10px">${a.trades ? pct(a.wins / a.trades, 0) : "—"}</span></div></div>`;
}

// ================================================================ order book
async function pollBook() {
  if (S.screen !== "markets") return;
  try {
    const b = await api("book?symbol=" + S.sym), N = Math.max(4, Math.min(12, Math.floor(($("ob").clientHeight - 44) / 34))), asks = b.asks.slice(0, N), bids = b.bids.slice(0, N);
    let ca = 0, cb = 0; const ac = asks.map(([p, q]) => [p, q, (ca += q)]), bc = bids.map(([p, q]) => [p, q, (cb += q)]), mx = Math.max(ca, cb);
    const row = ([p, q, c], col) => `<div class="obr"><b style="width:${(c / mx) * 100}%;background:${col}"></b><span class="${col === COL.up ? "up" : "down"}">${fmtPx(p)}</span><span>${fmtQty(q)}</span><span class="dim">${fmtQty(c)}</span></div>`;
    const sp = asks[0][0] - bids[0][0], mid = (asks[0][0] + bids[0][0]) / 2;
    $("ob").innerHTML = `<div class="obr dim" style="font-family:var(--sans);font-size:10px"><span>Price</span><span>Size</span><span>Total</span></div>` +
      ac.slice().reverse().map((r) => row(r, COL.down)).join("") + `<div class="obmid num">${fmtPx(mid)} <span class="dim" style="font-weight:400;font-size:10.5px">mid</span></div>` + bc.map((r) => row(r, COL.up)).join("");
    $("obSpread").textContent = `spread ${fmtPx(sp)} · ${((sp / mid) * 1e4).toFixed(2)} bps`;
    drawDepth($("depth"), b);
  } catch (e) { /* transient */ }
}

// ================================================================ blotter
$("blSeg").onclick = (e) => { if (!e.target.dataset.bl) return; S.bl = e.target.dataset.bl; document.querySelectorAll("#blSeg button").forEach((b) => b.classList.toggle("on", b === e.target)); renderBlotter(); };
async function renderBlotter() {
  const el = $("blotter");
  try {
    if (S.bl === "dec") {
      if (!S.state?.ready) { el.innerHTML = `<div class="empty">No harness yet</div>`; return; }
      const d = await api("decisions?bars=4");
      $("blInfo").textContent = `primary ${d.model.toUpperCase()} · every symbol, every closed 5m bar`;
      el.innerHTML = `<table class="bl"><tr><th>Bar (UTC)</th><th class="l">Symbol</th><th>P(up)</th><th>P(tgt) L</th><th>EV long</th><th>P(tgt) S</th><th>EV short</th><th class="l">Action</th><th class="l">Reason</th></tr>` +
        d.rows.map((r) => `<tr><td class="num">${utc(r.t, true)}</td><td class="l"><b>${short(r.symbol)}</b>${r.validated ? ' <span class="vbadge ok">VALID</span>' : ""}</td><td class="num">${pct(r.p_up)}</td><td class="num">${pct(r.p_long)}</td>
          <td class="num ${r.ev_long >= 0 ? "up" : "down"}">${sgn(r.ev_long)}R</td><td class="num">${pct(r.p_short)}</td><td class="num ${r.ev_short >= 0 ? "up" : "down"}">${sgn(r.ev_short)}R</td>
          <td class="l"><span class="tag ${r.action.includes("EXPLORE") ? "exp" : r.action === "LONG" ? "long" : r.action === "SHORT" ? "short" : "pass"}">${r.action}</span></td><td class="l dim">${r.reason}</td></tr>`).join("") + "</table>";
    } else if (S.bl === "pos") {
      const p = S.state?.positions || []; $("blInfo").textContent = `${p.length} open`;
      el.innerHTML = p.length ? `<table class="bl"><tr><th class="l">Symbol</th><th class="l">Side</th><th>Entry</th><th>Last</th><th>Stop</th><th>Target</th><th>Qty</th><th>Risk</th><th>uP&amp;L</th><th>R</th><th class="l">Mode</th></tr>` +
        p.map((x) => `<tr><td class="l"><b>${short(x.symbol)}</b></td><td class="l"><span class="tag ${x.side > 0 ? "long" : "short"}">${x.side > 0 ? "LONG" : "SHORT"}</span></td><td class="num">${fmtPx(x.entry)}</td><td class="num">${fmtPx(x.last)}</td><td class="num down">${fmtPx(x.stop)}</td><td class="num up">${fmtPx(x.target)}</td><td class="num">${x.qty.toPrecision(4)}</td><td class="num">${usd(x.risk)}</td><td class="num ${x.upnl >= 0 ? "up" : "down"}">${usd(x.upnl)}</td><td class="num">${sgn(x.r_open)}R</td><td class="l">${x.mode}</td></tr>`).join("") + "</table>"
        : `<div class="empty">No open positions. In strict mode the model must clear every gate (validated skill, EV ≥ threshold after costs, direction agreement, no drift).</div>`;
    } else if (S.bl === "trd") {
      const d = await api("trades"); $("blInfo").textContent = `${d.stats.trades} trades · net ${usd(d.stats.net_pnl)}`;
      el.innerHTML = d.trades.length ? tradesTable(d.trades.slice(0, 60)) : `<div class="empty">No trades yet.</div>`;
    } else {
      const d = await api("tape?symbol=" + S.sym); $("blInfo").textContent = `${short(S.sym)} · last ${d.length} prints · live`;
      el.innerHTML = `<table class="bl"><tr><th class="l">Time (UTC)</th><th class="l">Side</th><th>Price</th><th>Size</th><th>Notional</th></tr>` +
        d.map((x) => `<tr><td class="l num">${new Date(x.ts).toISOString().slice(11, 23)}</td><td class="l ${x.side > 0 ? "up" : "down"}">${x.side > 0 ? "▲ BUY" : "▼ SELL"}</td><td class="num ${x.side > 0 ? "up" : "down"}">${fmtPx(x.price)}</td><td class="num">${fmtQty(x.qty)}</td><td class="num">$${fmtBig(x.qty * x.price)}</td></tr>`).join("") + "</table>";
    }
  } catch (e) { el.innerHTML = `<div class="empty">${e.message}</div>`; }
}
const tradesTable = (rows) => `<table class="bl"><tr><th class="l">Exit (UTC)</th><th class="l">Symbol</th><th class="l">Side</th><th>Entry</th><th>Exit</th><th>P&amp;L</th><th>R</th><th>EV</th><th>P(tgt)</th><th>IS</th><th>MFE / MAE</th><th>Funding</th><th class="l">Exit</th><th class="l">Mode · run</th><th class="l">Sizing</th></tr>` +
  rows.map((t) => `<tr><td class="l num">${utc(t.t_exit, true)}</td><td class="l"><b>${short(t.symbol)}</b></td><td class="l"><span class="tag ${t.side > 0 ? "long" : "short"}">${t.side > 0 ? "LONG" : "SHORT"}</span></td><td class="num">${fmtPx(t.entry)}</td><td class="num">${fmtPx(t.exit)}</td>
    <td class="num ${t.pnl >= 0 ? "up" : "down"}">${usd(t.pnl)}</td><td class="num ${t.r >= 0 ? "up" : "down"}">${sgn(t.r)}R</td><td class="num">${sgn(t.ev)}R</td><td class="num">${pct(t.p_target)}</td><td class="num" title="implementation shortfall vs decision price">${(t.is_bps ?? 0).toFixed(1)}bp</td><td class="num">${(t.mfe_r ?? 0).toFixed(2)} / ${(t.mae_r ?? 0).toFixed(2)}R</td><td class="num">${usd(-(t.funding || 0))}</td><td class="l">${t.reason}${t.be ? " ·BE" : ""}</td><td class="l">${t.mode} · ${t.run ?? 1}${t.venue && t.venue !== "paper" ? " · " + t.venue : ""}</td><td class="l dim" style="max-width:260px;overflow:hidden;text-overflow:ellipsis" title="${t.sizing || ""}">${t.sizing || ""}</td></tr>`).join("") + "</table>";

// ================================================================ analytics screens
const MC = { logit: COL.logit, gbm: COL.gbm, ens: COL.logit, evo: COL.logit };   // charts show one model at a time; identity comes from the label
const MLBL = { logit: "LOGIT", gbm: "GBM", ens: "ENS", evo: "EVO" };
const card = (cls, title, body) => `<div class="card ${cls}"><h3>${title}</h3>${body}</div>`;
const kpi = (cls, k, v, s = "") => `<div class="card kpi ${cls}"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`;
const leg = (items) => `<span class="legend">${items.map(([c, l, t]) => `<span><i class="${t || ""}" style="background:${c};border-color:${c}"></i>${l}</span>`).join("")}</span>`;
const notReady = () => `<div class="banner">The forecast harness hasn't been built yet. Run <code>python -m tessera harness backfill</code> and restart the server.</div>`;
S.evalModel = "evo"; S.evalQ = "long";

function probeCard(E) {
  const p = E.probes || {};
  const row = (k, v, ok, note) => `<tr><td class="l">${k}</td><td>${v}</td><td class="l">${ok ? '<span class="up">Pass</span>' : '<span class="down">Check</span>'}</td><td class="l dim">${note}</td></tr>`;
  return card("c6", "Consistency probes", `<table class="data"><tr><th class="l">Probe</th><th>Value</th><th class="l">Status</th><th class="l">What it checks</th></tr>
    ${row("Nested brackets", pct(p.nested_violation_rate, 2), p.nested_violation_rate < 0.01, "P(long target) ≤ P(short stop): the same price path can't do both")}
    ${row("Direction ↔ bracket", pct(p.dir_bracket_agreement, 1), p.dir_bracket_agreement > 0.6, "the side favoured by the brackets matches P(up)")}
    ${row("Mirror gap", p.mirror_gap_mean != null ? p.mirror_gap_mean.toFixed(4) : "—", (p.mirror_gap_mean ?? 0) < 0.05, "answer on the price-mirrored state, flipped back (p95 " + (p.mirror_gap_p95 != null ? p.mirror_gap_p95.toFixed(3) : "—") + ")")}
    ${row("Repeat determinism", p.repeat_determinism != null ? p.repeat_determinism.toFixed(2) : "—", p.repeat_determinism === 1, "same question twice → same answer (ASK re-checks live)")}</table>`);
}
function baselineCard(E) {
  const b = E.baselines?.summary; if (!b) return "";
  const e = E.baselines.edge_vs_cost, r = (k, l, n) => `<tr><td class="l">${l}</td><td class="${(b[k].mean ?? 0) >= 0 ? "up" : "down"}">${b[k].mean != null ? sgn(b[k].mean, 3) + "R" : "no trades"}</td><td>${(b[k].n || 0).toLocaleString()}</td><td class="l dim">${n}</td></tr>`;
  return card("c6", "Baselines · realised R per independent window (after costs)", `<table class="data"><tr><th class="l">Policy</th><th>Mean R</th><th>Windows</th><th class="l"></th></tr>
    ${r("model_side", `${MLBL[E.model]} preferred side`, "every window, no EV gate")}${r("always_long", "Always long", "")}${r("always_short", "Always short", "")}${r("base_policy", "Base-rate-only policy", "same gates, EV from base rates: the control")}</table>
    <div class="note">Edge vs cost: gross <b>${sgn(e.gross_r, 3)}R</b> − cost <b>${e.cost_r != null ? e.cost_r.toFixed(3) : "—"}R</b> = net <b class="${(e.net_r ?? 0) >= 0 ? "up" : "down"}">${sgn(e.net_r, 3)}R</b> per window. Per-symbol break-even costs are on the Validation screen.</div>`);
}
async function renderEval() {
  const el = $("scr-eval");
  if (!S.state?.ready) { el.innerHTML = notReady(); return; }
  if (!el.innerHTML) el.innerHTML = `<div class="loading">Scoring every forecast…</div>`;
  try {
    const ms = S.state.config.models, res = await Promise.all(ms.map((m) => api("eval?model=" + m)));
    S.eval = Object.fromEntries(ms.map((m, i) => [m, res[i]])); if (!S.eval[S.evalModel]) S.evalModel = ms[0];
  } catch (e) { el.innerHTML = `<div class="banner">${e.message}</div>`; return; }
  drawEval();
}
function drawEval() {
  const el = $("scr-eval"), E = S.eval[S.evalModel], q = S.evalQ, r = E.questions[q], mc = MC[S.evalModel];
  const qs = Object.keys(E.questions);
  const rows = Object.keys(S.eval).flatMap((m) => qs.map((qq) => { const x = S.eval[m].questions[qq]; if (!x.n) return "";
    return `<tr><td class="l"><b>${MLBL[m]}</b> · ${x.label}</td><td>${x.n.toLocaleString()}</td><td>${x.ll_cal.toFixed(4)}</td><td>${x.ll_raw.toFixed(4)}</td><td>${x.ll_base.toFixed(4)}</td>
      <td class="${x.skill_base >= 0 ? "up" : "down"}">${sgn(x.skill_base * 100, 2)}%</td><td>[${sgn(x.skill_ci[0] * 100, 2)}, ${sgn(x.skill_ci[1] * 100, 2)}]</td><td>${x.auc != null ? x.auc.toFixed(3) : "—"}</td><td>${x.ece_cal != null ? x.ece_cal.toFixed(3) : "—"}</td><td>${pct(x.accuracy)} / ${pct(x.majority)}</td><td>${x.weight.toFixed(2)}</td></tr>`; })).join("");
  el.innerHTML = `<div class="bar"><h1>Forecast evaluation</h1><div class="seg" id="evM">${Object.keys(S.eval).map((m) => `<button data-m="${m}">${MLBL[m]}</button>`).join("")}</div><a class="tbtn" href="/api/x/report.md" download>Report (.md)</a>
      <div class="qpills" id="evQ">${qs.map((x) => `<button data-q="${x}" class="${x === q ? "on" : ""}">${QL[x]}</button>`).join("")}</div></div>
    <p class="lead">Every closed 5m bar, each model answers six questions for every symbol, whether or not anything is traded. The market labels each answer an hour later. Scores use only <b>independent windows</b> (one per symbol per hour), because overlapping windows would overstate the evidence. <b>Skill</b> = improvement of the calibrated forecast over the trailing base rates it was shown (RPS / Brier), with a 90% bootstrap interval.</p>
    <div class="grid">
      ${kpi("c3", `Skill vs base rates · ${QL[q]}`, `<span class="${r.skill_base >= 0 ? "up" : "down"}">${sgn(r.skill_base * 100, 2)}%</span>`, `90% CI [${sgn(r.skill_ci[0] * 100, 2)}%, ${sgn(r.skill_ci[1] * 100, 2)}%] · ${r.skill_ci[0] > 0 ? "significant" : "not significant"}`)}
      ${kpi("c3", "Log loss · calibrated / raw / base", r.ll_cal.toFixed(4), `raw ${r.ll_raw.toFixed(4)} · base ${r.ll_base.toFixed(4)} · climatology ${r.ll_clim.toFixed(4)}`)}
      ${kpi("c2", r.auc != null ? `AUC · "${r.event}"` : "RPS", r.auc != null ? r.auc.toFixed(3) : r.rps_cal.toFixed(4), r.auc != null ? `base rates ${r.auc_base != null ? r.auc_base.toFixed(3) : "—"}` : `base ${r.rps_base.toFixed(4)}`).replace("c2", "c3")}
      ${kpi("c3", "Calibration weight w", r.weight.toFixed(2), `${r.n.toLocaleString()} independent windows · ECE ${r.ece_cal != null ? r.ece_cal.toFixed(3) : "—"} · mirror gap ${E.mirror_gap != null ? E.mirror_gap.toFixed(3) : "—"}`)}
      ${r.rel_cal ? card("c5", `Reliability · P(${r.event}) ${leg([[mc, "calibrated", "ln"], [COL.t2, "raw model", "dash"], [COL.base, "base rates", "ln"]])}`, `<div class="ch"><canvas id="evRel"></canvas></div><div class="note">Points on the dashed diagonal = perfectly calibrated. Dot size ∝ number of forecasts.</div>`)
        : card("c5", `PIT histogram · return distribution ${leg([[mc, "calibrated"], [COL.base, "base rates"]])}`, `<div class="ch"><canvas id="evPit"></canvas></div><div class="note">Flat at 1.0 = calibrated distribution. U-shape = over-confident, hump = under-confident.</div>`)}
      ${card("c7", `Walk-forward · skill vs base by day ${leg([[COL.up, "beats base"], [COL.down, "worse than base"]])}`, `<div class="ch"><canvas id="evFold"></canvas></div>`)}
      ${card("c5", `Log-loss reduction vs climatology · ${QL[q]} ${leg([[mc, "calibrated"], [COL.t2, "raw"], [COL.base, "base rates"]])}`, `<div class="chs"><canvas id="evScore"></canvas></div><div class="note">Higher is better. Climatology = pooled class frequencies over the whole test (log loss ${r.ll_clim.toFixed(4)}); it peeks at the future, so it's a reference, not a competitor.</div>`)}
      ${E.ev_ranking && E.ev_ranking.buckets ? card("c7", `EV ranking · predicted EV vs realised bracket R (deciles) ${leg([[COL.up, "realised R ≥ 0"], [COL.down, "realised R < 0"]])}`, `<div class="chs"><canvas id="evRank"></canvas></div><div class="note">Spearman ρ = <b>${E.ev_ranking.spearman}</b> over ${E.ev_ranking.n.toLocaleString()} windows. If the model ranks opportunities well, bars rise left to right. ${E.ev_ranking.note}.</div>`) : card("c7", "EV ranking", `<div class="note">Shown for the primary model (${S.state.config.primary.toUpperCase()}). Switch the primary in the header to inspect the other.</div>`)}
      ${probeCard(E)}
      ${baselineCard(E)}
      ${card("c12", "All questions · all models · table view", `<div style="overflow:auto"><table class="data"><tr><th class="l">Model · question</th><th>Windows</th><th>LL cal</th><th>LL raw</th><th>LL base</th><th>Skill vs base</th><th>90% CI</th><th>AUC</th><th>ECE</th><th>Acc / majority</th><th>w</th></tr>${rows}</table></div>`)}
    </div>`;
  document.querySelectorAll("#evM button").forEach((b) => { b.classList.toggle("on", b.dataset.m === S.evalModel); b.onclick = () => { S.evalModel = b.dataset.m; drawEval(); }; });
  document.querySelectorAll("#evQ button").forEach((b) => (b.onclick = () => { S.evalQ = b.dataset.q; drawEval(); }));
  if (r.rel_cal) new Reliability($("evRel")).set([{ name: "base rates", color: COL.base, bins: r.rel_base }, { name: "raw model", color: COL.t2, dash: true, bins: r.rel_raw }, { name: "calibrated", color: mc, bins: r.rel_cal }]);
  else new Bars($("evPit"), { fmt: (v) => v.toFixed(2), color: () => mc, name: "density", refs: [{ v: 1, color: COL.t3 }] }).set(r.pit.map((v, i) => ({ label: (i / 10).toFixed(1), v, tip: `PIT ${(i / 10).toFixed(1)}–${((i + 1) / 10).toFixed(1)}` })));
  new Bars($("evFold"), { fmt: (v) => (v * 100).toFixed(1) + "%", name: "skill vs base", labelEvery: Math.ceil(r.folds.length / 12) }).set(r.folds.map((f) => ({ label: new Date(f.day).toISOString().slice(5, 10), v: f.skill, n: f.n, tip: new Date(f.day).toISOString().slice(0, 10) })));
  const imp = (x) => (r.ll_clim - x) / r.ll_clim;
  new Bars($("evScore"), { horizontal: true, fmt: (v) => (v * 100).toFixed(2) + "%", name: "log-loss reduction vs climatology", color: (v, d) => d.c, p: { l: 110, r: 16, t: 6, b: 24 } }).set([
    { label: "calibrated", v: imp(r.ll_cal), c: mc, tip: `calibrated · log loss ${r.ll_cal.toFixed(4)}` }, { label: "raw model", v: imp(r.ll_raw), c: COL.t2, tip: `raw model · log loss ${r.ll_raw.toFixed(4)}` },
    { label: "base rates", v: imp(r.ll_base), c: COL.base, tip: `trailing base rates · log loss ${r.ll_base.toFixed(4)}` }]);
  if (E.ev_ranking && E.ev_ranking.buckets) new Bars($("evRank"), { fmt: (v) => v.toFixed(2) + "R", name: "realised R" }).set(E.ev_ranking.buckets.map((b, i) => ({ label: sgn(b.ev), v: b.realised, n: b.n, tip: `decile ${i + 1} · mean EV ${sgn(b.ev)}R` })));
}

async function renderValid() {
  const el = $("scr-valid"); if (!S.state?.ready) { el.innerHTML = notReady(); return; }
  if (!el.innerHTML) el.innerHTML = `<div class="loading">Bootstrapping…</div>`;
  let v; try { v = await api("valid"); } catch (e) { el.innerHTML = `<div class="banner">${e.message}</div>`; return; }
  const nv = v.symbols.filter((s) => s.validated).length, dr = v.drift.series;
  el.innerHTML = `<div class="bar"><h1>Validation</h1><span class="pill">${v.primary.toUpperCase()} primary</span></div>
    <p class="lead">Strict trades on a symbol need proof: the <b>90% bootstrap interval</b> of the primary model's bracket skill vs base rates must sit entirely <b>above zero</b> (≥ ${v.min_windows} independent windows). Skill is broken down by hour, session and regime to find where the edge lives, and a <b>Page-Hinkley</b> detector watches for the model getting worse than base rates, pausing strict trading if it does.</p>
    <div class="grid">
      ${kpi("c3", "Validated symbols", `${nv} / ${v.symbols.length}`, "bracket skill CI > 0")}
      ${kpi("c3", "Drift status", v.drift.alarm ? '<span class="down">Alarm</span>' : '<span class="up">Stable</span>', `Page-Hinkley λ = ${v.drift.lambda}`)}
      ${kpi("c3", "Retrains", v.train_log.length, v.train_log.length ? `last on ${v.train_log[v.train_log.length - 1].rows.toLocaleString()} rows · ${v.train_log[v.train_log.length - 1].seconds}s` : "")}
      ${kpi("c3", "Windows per symbol", v.symbols[0]?.n?.toLocaleString() || "—", "independent, matured, out-of-sample")}
      ${card("c6", `Per-symbol bracket skill · 90% CI ${leg([[COL.up, "validated"], [COL.base, "not validated"]])}`, `<div style="height:${Math.max(260, v.symbols.length * 26 + 40)}px"><canvas id="vaF" style="width:100%;height:100%"></canvas></div>`)}
      ${card("c6", `Page-Hinkley drift statistic ${leg([[COL.logit, "PH statistic", "ln"], [COL.down, "alarm threshold λ", "dash"]])}`, `<div class="ch" style="height:${Math.max(260, v.symbols.length * 26 + 40)}px"><canvas id="vaD"></canvas></div>`)}
      ${card("c6", "Skill by hour (UTC) · with 90% CI", `<div class="ch"><canvas id="vaH"></canvas></div>`)}
      ${card("c3", "By session", `<div class="ch"><canvas id="vaS"></canvas></div>`)}
      ${card("c3", "By regime", `<div class="ch"><canvas id="vaR"></canvas></div>`)}
      ${card("c6", "By market event · skill with 90% CI", `<div class="ch"><canvas id="vaE"></canvas></div><div class="note">Does the edge live in specific bars (volume spikes, range breaks…)? Use <b>trade trigger = events</b> in CONFIG if it does.</div>`)}
      ${card("c6", "Edge vs cost · per symbol (R per window)", `<div style="overflow:auto"><table class="data"><tr><th class="l">Symbol</th><th>Gross</th><th>Cost</th><th>Net</th><th>Stop</th><th>Break-even cost</th></tr>${v.edge_vs_cost.map((e) => `<tr><td class="l"><b>${short(e.symbol)}</b></td><td class="${e.gross_r >= 0 ? "up" : "down"}">${sgn(e.gross_r, 3)}R</td><td>${e.cost_r.toFixed(3)}R</td><td class="${e.net_r >= 0 ? "up" : "down"}">${sgn(e.net_r, 3)}R</td><td>${e.stop_bps.toFixed(0)}bp</td><td>${e.breakeven_cost_bps.toFixed(1)}bp</td></tr>`).join("")}</table></div><div class="note">Break-even cost = round-trip cost (bp) at which the model's preferred side stops making money. Base-rate-only control policy: ${v.base_policy.mean != null ? sgn(v.base_policy.mean, 3) + "R over " + v.base_policy.n + " windows" : "never trades"}.</div>`)}
      ${execCard(v.execution)}
      ${card("c12", "Per-symbol · table view", `<table class="data"><tr><th class="l">Symbol</th><th>Windows</th><th>Skill</th><th>90% CI low</th><th>90% CI high</th><th class="l">Status</th></tr>${v.symbols.map((s) => `<tr><td class="l"><b>${short(s.symbol)}</b></td><td>${(s.n || 0).toLocaleString()}</td><td class="${s.skill >= 0 ? "up" : "down"}">${sgn((s.skill || 0) * 100, 2)}%</td><td>${sgn((s.lo || 0) * 100, 2)}%</td><td>${sgn((s.hi || 0) * 100, 2)}%</td><td class="l">${s.validated ? '<span class="up">Validated</span>' : '<span class="dim">Not validated</span>'}</td></tr>`).join("")}</table>`)}
    </div>`;
  new Forest($("vaF")).set(v.symbols.map((s) => ({ label: short(s.symbol), v: s.skill, lo: s.lo, hi: s.hi, n: s.n, ok: s.validated })));
  new Line($("vaD"), { series: [{ key: "ph", label: "PH", color: COL.logit, area: true }], refs: [{ v: v.drift.lambda, color: COL.down, label: "λ" }], yFmt: (x) => x.toFixed(1), xFmt: (t) => new Date(t).toISOString().slice(5, 10), tipX: (t) => utc(t, true) + " UTC" })
    .set(dr.map((x) => x[0]), { ph: dr.map((x) => x[1]) });
  const ci = (a, lab) => a.filter((x) => x.n).map((x) => ({ label: lab(x), v: x.skill, lo: x.lo, hi: x.hi, n: x.n, tip: lab(x) }));
  new Bars($("vaH"), { fmt: (x) => (x * 100).toFixed(1) + "%", name: "skill", labelEvery: 2 }).set(ci(v.by_hour, (x) => String(x.hour).padStart(2, "0")));
  new Bars($("vaS"), { horizontal: true, fmt: (x) => (x * 100).toFixed(1) + "%", name: "skill", p: { l: 90, r: 12, t: 6, b: 24 } }).set(ci(v.sessions, (x) => x.session));
  new Bars($("vaE"), { horizontal: true, fmt: (x) => (x * 100).toFixed(1) + "%", name: "skill", p: { l: 110, r: 12, t: 6, b: 24 } }).set(ci(v.events, (x) => x.event));
  new Bars($("vaR"), { horizontal: true, fmt: (x) => (x * 100).toFixed(1) + "%", name: "skill", p: { l: 104, r: 12, t: 6, b: 24 } }).set(ci(v.regimes, (x) => x.regime));
}

function execCard(x) {
  if (!x || !x.n) return card("c12", "Execution quality", `<div class="empty">No fills yet.</div>`);
  const mk = x.markouts_bps || {};
  return card("c12", "Execution quality", `<div class="kgrid">
    <div><div class="k">Implementation shortfall</div><div class="v">${x.is_bps_mean.toFixed(2)}bp</div><div class="s">p90 ${x.is_bps_p90.toFixed(1)}bp vs decision price</div></div>
    <div><div class="k">Markouts 5m / 15m / 60m</div><div class="v">${["5m", "15m", "60m"].map((k) => (mk[k] != null ? sgn(mk[k], 1) : "—")).join(" / ")}bp</div><div class="s">signed in the trade's favour</div></div>
    <div><div class="k">MFE / MAE</div><div class="v">${x.mfe_r.toFixed(2)} / ${x.mae_r.toFixed(2)}R</div><div class="s">best / worst excursion while open</div></div>
    <div><div class="k">Fees · funding</div><div class="v">${usd(x.fees)} · ${usd(x.funding)}</div><div class="s">maker share ${pct(x.maker_share, 0)}</div></div>
    <div><div class="k">Missed entries</div><div class="v">${x.missed}</div><div class="s">${x.missed_hypothetical_r != null ? "would have made " + sgn(x.missed_hypothetical_r) + "R each" : Object.entries(x.missed_reasons || {}).map(([k, v]) => k + " " + v).join(" · ") || "—"}</div></div></div>`);
}
async function renderTrades() {
  const el = $("scr-trades"); if (!S.state?.ready) { el.innerHTML = notReady(); return; }
  let d; try { d = await api("trades"); } catch (e) { el.innerHTML = `<div class="banner">${e.message}</div>`; return; }
  const s = d.stats, ex = Object.entries(s.exit_reasons || {});
  el.innerHTML = `<div class="bar"><h1>Trades</h1><span class="pill">paper · ${window.DATA_VENUE || "Bybit"} live data</span></div>
    <p class="lead">Every paper trade: IOC-style entry with slippage, bracket anchored to the fill (stop = 1σ of the 1-hour GARCH forecast, target = ${S.eval?.logit?.rr || 1.5}× stop), 1-hour time stop, taker fees on entries/stops, maker fee on targets. Strict trades need every gate; explore trades (if enabled) are data collection at ¼ risk.</p>
    <div class="grid">
      ${kpi("c3", "Net P&L", `<span class="${s.net_pnl >= 0 ? "up" : "down"}">${usd(s.net_pnl)}</span>`, `${sgn(s.return_pct, 2)}% · fees ${usd(s.fees)}`)}
      ${kpi("c3", "Trades · win rate", `${s.trades} · ${s.win_rate != null ? pct(s.win_rate, 0) : "—"}`, `${s.strict} strict · ${s.explore} explore`)}
      ${kpi("c3", "Average R · profit factor", `${s.avg_r != null ? sgn(s.avg_r) + "R" : "—"}`, `PF ${s.profit_factor ?? "—"} · EV→R ρ ${s.ev_vs_r_spearman ?? "—"}`)}
      ${kpi("c3", "Max drawdown", usd(s.max_drawdown), `avg slippage ${s.avg_slippage_bps ?? "—"} bps`)}
      ${card("c8", "Equity curve", `<div class="ch"><canvas id="trE"></canvas></div>`)}
      ${card("c4", `R multiples ${leg([[COL.up, "winners"], [COL.down, "losers"]])}`, `<div class="ch"><canvas id="trR"></canvas></div><div class="note">Exits: ${ex.map(([k, v]) => `${k} ${v}`).join(" · ") || "—"}</div>`)}
      ${card("c12", "Runs · each config change starts a new run so results never mix", `<table class="data"><tr><th class="l">Run</th><th class="l">Label</th><th class="l">Mode · primary</th><th>Bars</th><th>Signals</th><th>Trades</th><th>Net P&amp;L</th><th>Win rate</th><th>Avg R</th><th>PF</th></tr>${d.runs.map((r) => `<tr><td class="l"><b>${r.id}</b></td><td class="l">${r.label}</td><td class="l">${r.mode ? r.mode + " · " + r.primary : ""}</td><td>${(r.bars || 0).toLocaleString()}</td><td>${r.signals ?? ""}</td><td>${r.trades}</td><td class="${(r.net_pnl || 0) >= 0 ? "up" : "down"}">${usd(r.net_pnl)}</td><td>${r.win_rate != null ? pct(r.win_rate, 0) : "—"}</td><td>${r.avg_r != null ? sgn(r.avg_r) + "R" : "—"}</td><td>${r.profit_factor ?? "—"}</td></tr>`).join("")}</table>`)}
      ${d.missed.length ? card("c12", `Missed entries · ${d.missed.length}`, `<div style="overflow:auto;max-height:220px"><table class="data"><tr><th class="l">Time</th><th class="l">Symbol</th><th class="l">Side</th><th>Price</th><th class="l">Why</th><th class="l">Mode</th></tr>${d.missed.slice(0, 60).map((m) => `<tr><td class="l">${utc(m.t, true)}</td><td class="l">${short(m.symbol)}</td><td class="l">${m.side > 0 ? "LONG" : "SHORT"}</td><td>${fmtPx(m.price)}</td><td class="l">${m.why}</td><td class="l">${m.mode}</td></tr>`).join("")}</table></div>`) : ""}
      ${card("c12", "Trade log", d.trades.length ? `<div style="overflow:auto">${tradesTable(d.trades)}</div>` : `<div class="empty">No trades. In strict mode that is a result, not a bug: the model hasn't shown an edge that survives costs. Switch on Explore in the header to collect data at reduced risk.</div>`)}
    </div>`;
  new Line($("trE"), { series: [{ key: "e", label: "equity", color: COL.logit, area: true }], yFmt: (v) => "$" + v.toFixed(0), xFmt: (t) => new Date(t).toISOString().slice(5, 10), tipX: (t) => utc(t, true) + " UTC", refs: [{ v: S.state.config.equity0, color: COL.t3, label: "start" }] })
    .set(d.equity.map((x) => x[0]), { e: d.equity.map((x) => x[1]) });
  const bins = [-1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2]; const cnt = bins.slice(0, -1).map((b, i) => d.r_values.filter((r) => r >= b && r < bins[i + 1]).length);
  new Bars($("trR"), { fmt: (v) => v.toFixed(0), name: "trades", color: (v, x) => (x.mid >= 0 ? COL.up : COL.down) }).set(cnt.map((c, i) => ({ label: bins[i].toFixed(1), v: c, mid: bins[i] + 0.25, tip: `${bins[i]}R … ${bins[i + 1]}R` })));
}

async function renderLog() {
  const el = $("scr-log"); if (!S.state?.ready) { el.innerHTML = notReady(); return; }
  const d = await api("events?limit=400");
  const ic = { trade: "T", good: "+", warn: "!", error: "×", info: "·" }, cc = { trade: "var(--text)", good: "var(--up)", warn: "var(--warn)", error: "var(--down)", info: "var(--text-3)" };
  el.innerHTML = `<div class="bar"><h1>System log</h1><span class="pill">${d.events.length} events</span></div><div class="card evlog" style="padding:0">${d.events.map((e) => `<div class="e"><span class="t">${utc(e.t, true)} UTC</span><span style="color:${cc[e.level]}">${ic[e.level] || "·"}</span><span>${e.text}</span></div>`).join("")}</div>`;
}

// ================================================================ polling loop
async function pollState() {
  try { S.state = await api("state"); } catch (e) { S.state = null; }
  renderHeader(); renderAcct();
  if (S.bl === "pos" && S.screen === "markets") renderBlotter();
}
(async function boot() {
  await pollState(); await pollQuotes();
  if (S.state?.universe && !S.quotes[S.sym]) S.sym = S.state.universe[0];
  renderInst(); loadChart(); loadSignal(); pollBook(); renderBlotter();
  const h = location.hash.slice(1); if (h) show(h);
  setInterval(pollState, 4000); setInterval(pollQuotes, 4000); setInterval(pollBook, 2500); setInterval(refreshLast, 5000);
  let lastBar = S.state?.last_bar;
  setInterval(() => { if (S.state && S.state.last_bar !== lastBar) { lastBar = S.state.last_bar; loadSignal(); loadMarkers(); if (S.bl === "dec") renderBlotter(); } }, 4000);
  setInterval(() => { if (S.bl === "tape" && S.screen === "markets") renderBlotter(); }, 3000);
})();
