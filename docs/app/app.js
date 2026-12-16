/* Tessera mobile: live markets, the options vol desk and the published track record.
   One codebase for the installable web app, the Android app and the iOS app. Public data only;
   nothing here places orders. */
"use strict";
const VERSION = "0.7.0";
const $ = (id) => document.getElementById(id);
const CSSV = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const C = { up: CSSV("--up"), down: CSSV("--down"), blue: CSSV("--blue"), brass: CSSV("--brass"), brass2: CSSV("--brass-2"), text: CSSV("--text"), t2: CSSV("--text-2"), t3: CSSV("--text-3"), line: CSSV("--line"), line2: CSSV("--line-2"), panel: CSSV("--panel"), bg: CSSV("--bg") };
const SITE = "https://alijaipuri.github.io/tessera/";
const WEB = /^https?:$/.test(location.protocol) && location.hostname !== "appassets.androidplatform.net";
const short = (s) => s.replace(/USDT$/, "");
const pct = (v, d = 1) => (v == null || !isFinite(v) ? "—" : (v * 100).toFixed(d) + "%");
const sgn = (v, d = 2) => (v == null || !isFinite(v) ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(d));
const usd = (v, d = 0) => (v == null || !isFinite(v) ? "—" : (v < 0 ? "−$" : "$") + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const big = (v) => { if (v == null || !isFinite(v)) return "—"; const a = Math.abs(v); return a >= 1e9 ? (v / 1e9).toFixed(2) + "B" : a >= 1e6 ? (v / 1e6).toFixed(1) + "M" : a >= 1e3 ? (v / 1e3).toFixed(1) + "K" : v.toFixed(0); };
const fmtPx = (v) => { if (v == null || !isFinite(v)) return "—"; const a = Math.abs(v), d = a >= 100 ? 2 : a >= 1 ? 4 : a >= 0.01 ? 5 : 7; return v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); };
const NAMES = { BTCUSDT: "Bitcoin", ETHUSDT: "Ether", SOLUSDT: "Solana", XRPUSDT: "XRP", DOGEUSDT: "Dogecoin", BNBUSDT: "BNB", HYPEUSDT: "Hyperliquid", LINKUSDT: "Chainlink",
  XAUUSDT: "Gold", NVDAUSDT: "NVIDIA", TSLAUSDT: "Tesla", AAPLUSDT: "Apple", AVAXUSDT: "Avalanche", LTCUSDT: "Litecoin" };
const DEFAULT_SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT", "HYPEUSDT", "LINKUSDT", "XAUUSDT", "NVDAUSDT", "TSLAUSDT", "AAPLUSDT"];
const S = { tab: "markets", sym: null, tf: "5", quotes: {}, src: null, snap: null, coin: "BTC", exp: null, opt: null, level: null };

async function getJSON(u, ms = 12000) {
  const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), ms);
  try { const r = await fetch(u, { signal: ctl.signal, cache: "no-store" }); if (!r.ok) throw new Error("HTTP " + r.status); return await r.json(); }
  finally { clearTimeout(t); }
}
function status(kind, text) { const s = $("status"); s.className = "status " + kind; s.querySelector("span").textContent = text; }

// ================================================================ market data: Bybit, falling back to Coinbase
const CB = { BTCUSDT: "BTC-USD", ETHUSDT: "ETH-USD", SOLUSDT: "SOL-USD", XRPUSDT: "XRP-USD", DOGEUSDT: "DOGE-USD", LINKUSDT: "LINK-USD", AVAXUSDT: "AVAX-USD", LTCUSDT: "LTC-USD" };
const Bybit = {
  name: "Bybit",
  async quotes(syms) {
    const d = await getJSON("https://api.bybit.com/v5/market/tickers?category=linear");
    if (d.retCode !== 0) throw new Error(d.retMsg);
    const out = {};
    for (const t of d.result.list) if (syms.includes(t.symbol))
      out[t.symbol] = { last: +t.lastPrice, chg: +t.price24hPcnt, hi: +t.highPrice24h, lo: +t.lowPrice24h, turnover: +t.turnover24h, funding: t.fundingRate !== "" ? +t.fundingRate : null, oi: +t.openInterestValue, bid: +t.bid1Price, ask: +t.ask1Price };
    return out;
  },
  async bars(sym, tf) {
    const d = await getJSON(`https://api.bybit.com/v5/market/kline?category=linear&symbol=${sym}&interval=${tf}&limit=300`);
    return d.result.list.map((k) => ({ time: +k[0] / 1000, open: +k[1], high: +k[2], low: +k[3], close: +k[4] })).reverse();
  },
};
const Coinbase = {
  name: "Coinbase",
  async quotes(syms) {
    const out = {};
    await Promise.all(syms.filter((s) => CB[s]).map(async (s) => { const d = await getJSON(`https://api.exchange.coinbase.com/products/${CB[s]}/stats`);
      out[s] = { last: +d.last, chg: +d.last / +d.open - 1, hi: +d.high, lo: +d.low, turnover: +d.volume * +d.last }; }));
    return out;
  },
  async bars(sym, tf) {
    const g = { 5: 300, 60: 3600, 240: 21600, D: 86400 }[tf];
    const d = await getJSON(`https://api.exchange.coinbase.com/products/${CB[sym]}/candles?granularity=${g}`);
    return d.map((k) => ({ time: k[0], low: k[1], high: k[2], open: k[3], close: k[4] })).reverse();
  },
};
const syms = () => (S.snap ? S.snap.symbols : DEFAULT_SYMS);
async function pollQuotes() {
  for (const src of S.src ? [S.src, S.src === Bybit ? Coinbase : Bybit] : [Bybit, Coinbase]) {
    try { const q = await src.quotes(syms()); if (Object.keys(q).length) { if (!S.src) console.info("tessera:quotes", src.name, Object.keys(q).length); S.quotes = q; S.src = src; status("live", src.name + " · live"); renderList(); renderDetailHead(); return; } }
    catch (_) { /* next source */ }
  }
  status("err", "offline");
  if (!Object.keys(S.quotes).length) $("mList").innerHTML = `<div class="empty">Couldn't reach a public exchange from this network.<br>Pull to retry, or check your connection.</div>`;
}
function renderList() {
  const val = Object.fromEntries((S.snap?.validation || []).map((v) => [v.symbol, v.validated]));
  const rows = syms().filter((s) => S.quotes[s]);
  if (!rows.length) return;
  $("mList").innerHTML = rows.map((s) => { const q = S.quotes[s], up = q.chg >= 0;
    return `<div class="wrow" data-s="${s}"><div><b>${short(s)}${val[s] ? "<i>◆</i>" : ""}</b><small>${NAMES[s] || s}</small></div><div class="p">${fmtPx(q.last)}</div><div class="pill ${up ? "up" : "down"}">${up ? "+" : "−"}${Math.abs(q.chg * 100).toFixed(2)}%</div></div>`; }).join("");
  $("mList").querySelectorAll(".wrow").forEach((r) => (r.onclick = () => openDetail(r.dataset.s)));
  $("mSub").textContent = `${rows.length} markets · ${S.src.name} · ◆ = model validated on this market`;
}

// ================================================================ market detail
let chart = null, candles = null;
function openDetail(sym) { S.sym = sym; go("detail", sym); }
function renderDetailHead() {
  if (S.tab !== "detail" || !S.sym) return;
  const q = S.quotes[S.sym] || {};
  $("dSym").innerHTML = `${short(S.sym)} <span class="dim" style="font:14px var(--sans)">${NAMES[S.sym] || ""}</span>`;
  $("dPx").textContent = fmtPx(q.last);
  $("dChg").innerHTML = q.chg != null ? `<span class="${q.chg >= 0 ? "up" : "down"}">${sgn(q.chg * 100)}% · 24h</span>` : "";
  const st = [["24h high", fmtPx(q.hi)], ["24h low", fmtPx(q.lo)], ["Turnover", "$" + big(q.turnover)], ["Spread", q.bid && q.ask ? ((q.ask - q.bid) / ((q.ask + q.bid) / 2) * 1e4).toFixed(2) + "bp" : "—"]];
  if (q.funding != null) st.push(["Funding", (q.funding * 1e4).toFixed(2) + "bp"], ["Open interest", "$" + big(q.oi)]);
  $("dStats").innerHTML = st.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
}
async function renderDetail() {
  renderDetailHead();
  if (!chart) {
    chart = LightweightCharts.createChart($("dChart"), { autoSize: true, layout: { background: { type: "solid", color: C.bg }, textColor: C.t2, fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11 },
      grid: { vertLines: { color: "#111827" }, horzLines: { color: "#111827" } }, rightPriceScale: { borderColor: C.line }, timeScale: { borderColor: C.line, timeVisible: true },
      handleScale: { axisPressedMouseMove: false }, crosshair: { vertLine: { color: "#4b5570", labelBackgroundColor: "#253047" }, horzLine: { color: "#4b5570", labelBackgroundColor: "#253047" } } });
    candles = chart.addCandlestickSeries({ upColor: C.up, downColor: C.down, borderVisible: false, wickUpColor: C.up, wickDownColor: C.down });
  }
  const src = S.src || Bybit;
  try { const b = await src.bars(S.sym, S.tf); candles.setData(b); chart.timeScale().fitContent(); }
  catch (_) { if (src === Bybit && CB[S.sym]) { try { candles.setData(await Coinbase.bars(S.sym, S.tf)); chart.timeScale().fitContent(); } catch (_) {} } }
  const v = (S.snap?.validation || []).find((x) => x.symbol === S.sym);
  const tr = (S.snap?.trades?.list || []).filter((t) => t.symbol === S.sym);
  $("dModel").innerHTML = `<h3>What the model says</h3>` + (v ? `<p style="margin:0">${v.validated ? `<b class="up">◆ Validated.</b> Out-of-sample skill ${sgn(v.skill * 100)}% over the base rate, 90% interval [${sgn(v.lo * 100)}%, ${sgn(v.hi * 100)}%] on ${v.n.toLocaleString()} independent windows.` : `<b>Not validated.</b> Skill ${sgn(v.skill * 100)}%, interval [${sgn(v.lo * 100)}%, ${sgn(v.hi * 100)}%] still includes zero, so the model stays out of this market.`}</p>` : `<p class="note" style="margin:0">This market is not in the published snapshot.</p>`)
    + (tr.length ? `<p class="note">${tr.length} paper trade${tr.length > 1 ? "s" : ""} here, net ${usd(tr.reduce((a, t) => a + t.pnl, 0), 2)}.</p>` : "");
}
$("dTf").onclick = (e) => { const v = e.target.dataset.v; if (!v) return; S.tf = v; $("dTf").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === v)); renderDetail(); };
$("dBack").onclick = () => history.length > 1 ? history.back() : go("markets");

// ================================================================ options desk (Deribit, Bybit fallback)
const erf = (x) => { const s = Math.sign(x); x = Math.abs(x); const t = 1 / (1 + 0.3275911 * x);
  return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x)); };
const N = (x) => 0.5 * (1 + erf(x / Math.SQRT2));
function black(F, K, T, s, cp) { const sq = Math.max(s * Math.sqrt(T), 1e-12), d1 = (Math.log(F / K) + 0.5 * sq * sq) / sq, d2 = d1 - sq;
  return cp > 0 ? F * N(d1) - K * N(d2) : K * N(-d2) - F * N(-d1); }
function ivFromPrice(px, F, K, T, cp) {
  if (!(px > Math.max(0, cp * (F - K)) && px < (cp > 0 ? F : K))) return null;
  let lo = 1e-3, hi = 8; for (let i = 0; i < 70; i++) { const m = (lo + hi) / 2; black(F, K, T, m, cp) > px ? (hi = m) : (lo = m); } return (lo + hi) / 2;
}
const MON = { JAN: 0, FEB: 1, MAR: 2, APR: 3, MAY: 4, JUN: 5, JUL: 6, AUG: 7, SEP: 8, OCT: 9, NOV: 10, DEC: 11 };
const expiryMs = (code) => { const m = code.match(/^(\d{1,2})([A-Z]{3})(\d{2})$/); return m ? Date.UTC(2000 + +m[3], MON[m[2]], +m[1], 8) : null; };
async function chainDeribit(coin) {
  const d = await getJSON(`https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=${coin}&kind=option`, 30000);
  return d.result.map((x) => { const [, e, k, cp] = x.instrument_name.split("-"), F = x.underlying_price;
    return { exp: expiryMs(e), K: +k, cp: cp === "C" ? 1 : -1, F, iv: (x.mark_iv || 0) / 100, bid: x.bid_price ? x.bid_price * F : null, ask: x.ask_price ? x.ask_price * F : null, oi: x.open_interest || 0 }; });
}
async function chainBybit(coin) {
  const d = await getJSON(`https://api.bybit.com/v5/market/tickers?category=option&baseCoin=${coin}`, 30000);
  return d.result.list.map((x) => { const p = x.symbol.split("-"), n = (v) => (+v > 0 ? +v : null);
    return { exp: expiryMs(p[1]), K: +p[2], cp: p[3] === "C" ? 1 : -1, F: +x.underlyingPrice, iv: +x.markIv || 0, bid: n(x.bid1Price), ask: n(x.ask1Price), oi: +x.openInterest || 0 }; });
}
function buildSurface(rows, venue) {
  const now = Date.now(), byExp = new Map();
  for (const r of rows) if (r.exp && r.exp - now > 3600e3 && r.F > 0) (byExp.get(r.exp) || byExp.set(r.exp, []).get(r.exp)).push(r);
  const slices = [];
  for (const [exp, opts] of [...byExp].sort((a, b) => a[0] - b[0])) {
    const T = (exp - now) / (365 * 864e5), Fs = opts.map((o) => o.F).sort((a, b) => a - b), F = Fs[Fs.length >> 1];
    const pts = opts.filter((o) => o.iv > 0 && ((o.cp > 0 && o.K >= F) || (o.cp < 0 && o.K < F))).sort((a, b) => a.K - b.K)
      .map((o) => ({ K: o.K, iv: o.iv, bidIv: o.bid ? ivFromPrice(o.bid, F, o.K, T, o.cp) : null, askIv: o.ask ? ivFromPrice(o.ask, F, o.K, T, o.cp) : null, oi: o.oi,
                     nd1: N((Math.log(F / o.K) + 0.5 * o.iv * o.iv * T) / (o.iv * Math.sqrt(T))) }));
    if (pts.length < 5) continue;
    const ivAt = (K) => { if (K <= pts[0].K) return pts[0].iv; if (K >= pts[pts.length - 1].K) return pts[pts.length - 1].iv;
      for (let i = 1; i < pts.length; i++) if (pts[i].K >= K) { const a = pts[i - 1], b = pts[i]; return a.iv + (b.iv - a.iv) * (K - a.K) / (b.K - a.K); } };
    const atDelta = (target) => { for (let i = 1; i < pts.length; i++) { const a = pts[i - 1], b = pts[i]; if ((a.nd1 - target) * (b.nd1 - target) <= 0 && a.nd1 !== b.nd1) return a.iv + (b.iv - a.iv) * (target - a.nd1) / (b.nd1 - a.nd1); } return null; };
    const atm = ivAt(F), c25 = atDelta(0.25), p25 = atDelta(0.75);
    slices.push({ exp, T, days: T * 365, F, pts, ivAt, atm, c25, p25, rr: c25 != null && p25 != null ? c25 - p25 : null, bf: c25 != null && p25 != null ? (c25 + p25) / 2 - atm : null, oi: opts.reduce((a, o) => a + o.oi, 0) });
  }
  return { venue, t: now, slices };
}
function atmAt(slices, days) {   // constant-maturity ATM vol, linear in total variance
  const T = days / 365; if (!slices.length) return null;
  if (T <= slices[0].T) return slices[0].atm; const L = slices[slices.length - 1]; if (T >= L.T) return L.atm;
  for (let i = 1; i < slices.length; i++) if (slices[i].T >= T) { const a = slices[i - 1], b = slices[i], w = a.atm ** 2 * a.T + (b.atm ** 2 * b.T - a.atm ** 2 * a.T) * (T - a.T) / (b.T - a.T); return Math.sqrt(w / T); }
}
function probAbove(sl, L) {     // −∂C/∂K on the interpolated smile
  const h = sl.F * 0.002, c = (K) => black(sl.F, K, sl.T, sl.ivAt(K), 1);
  return Math.min(1, Math.max(0, (c(L - h) - c(L + h)) / (2 * h)));
}
let optBusy = false;
async function loadOptions() {
  if (optBusy) return; optBusy = true;
  try { await loadOptionsNow(); } finally { optBusy = false; }
}
async function loadOptionsNow() {
  if (!S.opt) $("oSub").textContent = "Pulling the option chain…";
  let rows = null, venue = null;
  for (const [name, fn] of [["Deribit", chainDeribit], ["Bybit", chainBybit]]) { try { rows = await fn(S.coin); venue = name; if (rows.length) break; } catch (_) { /* next */ } }
  if (!rows || !rows.length) { $("oSub").textContent = "No options venue reachable right now. Retrying…"; setTimeout(() => S.tab === "options" && loadOptions(), 15000); return; }
  S.opt = buildSurface(rows, venue);
  console.info("tessera:options", venue, S.opt.slices.length);
  const sl = S.opt.slices;
  if (!sl.find((s) => s.exp === S.exp)) S.exp = (sl.find((s) => s.days >= 7) || sl[sl.length - 1]).exp;
  $("oExp").innerHTML = sl.map((s) => `<option value="${s.exp}" ${s.exp === S.exp ? "selected" : ""}>${new Date(s.exp).toUTCString().slice(5, 16)} · ${s.days < 1 ? (s.days * 24).toFixed(0) + "h" : s.days.toFixed(0) + "d"}</option>`).join("");
  renderOptions();
}
function renderOptions() {
  const o = S.opt; if (!o) return;
  const sl = o.slices.find((s) => s.exp === S.exp) || o.slices[0];
  const n = o.slices.reduce((a, s) => a + s.pts.length, 0);
  $("oSub").textContent = `${o.venue} · ${o.slices.length} expiries · ${n} out-of-the-money quotes · ${new Date(o.t).toISOString().slice(11, 19)} UTC`;
  const a30 = atmAt(o.slices, 30), move = sl.atm * Math.sqrt(sl.T) * sl.F;
  $("oKpi").innerHTML = [["30-day ATM vol", pct(a30), "annualised implied"], ["ATM · this expiry", pct(sl.atm), `forward ${usd(sl.F)}`],
    ["25Δ risk reversal", sl.rr != null ? sgn(sl.rr * 100, 1) : "—", sl.rr == null ? "" : sl.rr < 0 ? "puts bid: crash cover" : "calls bid: upside demand"],
    ["Implied move", "±" + usd(move), `one s.d. to expiry (±${(sl.atm * Math.sqrt(sl.T) * 100).toFixed(1)}%)`]]
    .map(([k, v, s]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
  const lo = sl.F * Math.exp(-3 * sl.atm * Math.sqrt(sl.T)), hi = sl.F * Math.exp(3 * sl.atm * Math.sqrt(sl.T));
  const pts = sl.pts.filter((p) => p.K >= lo && p.K <= hi);
  plot($("oSmile"), { xFmt: (v) => "$" + (v >= 1e4 ? (v / 1e3).toFixed(0) + "k" : Math.round(v)), yFmt: (v) => (v * 100).toFixed(0), tipX: (v) => "strike " + usd(v), refs: [{ x: sl.F, label: "fwd" }],
    series: [{ label: "bid–ask", color: C.blue, kind: "range", pts: pts.filter((p) => p.bidIv && p.askIv && p.askIv - p.bidIv < 0.3).map((p) => [p.K, p.bidIv, p.askIv]) },
             { label: "mark", color: C.text, kind: "line", pts: pts.map((p) => [p.K, p.iv]) },
             { label: "mark", color: C.text, kind: "dots", pts: pts.map((p) => [p.K, p.iv]) }] });
  $("oSmileNote").textContent = `Implied vol (%) by strike, out-of-the-money options. Higher on the left = downside protection costs more.`;
  if (!S.level || Math.abs(S.level / sl.F - 1) > 0.6) S.level = Math.round(sl.F * 1.1 / 100) * 100;
  $("oLvl").value = S.level;
  const p = probAbove(sl, S.level);
  $("oProb").innerHTML = `${(p * 100).toFixed(1)}%<small>above ${usd(S.level)} on ${new Date(sl.exp).toUTCString().slice(5, 16)}</small>`;
  $("oTerm").innerHTML = `<table><tr><th>Expiry</th><th>Days</th><th>ATM</th><th>RR</th><th>Fly</th></tr>${o.slices.map((s) => `<tr class="${s.exp === sl.exp ? "sel" : ""}"><td>${new Date(s.exp).toUTCString().slice(5, 11)}</td><td>${s.days.toFixed(s.days < 10 ? 1 : 0)}</td><td>${pct(s.atm)}</td><td class="${s.rr < 0 ? "down" : "up"}">${s.rr != null ? sgn(s.rr * 100, 1) : "—"}</td><td>${s.bf != null ? sgn(s.bf * 100, 1) : "—"}</td></tr>`).join("")}</table>`;
}
$("oCoin").onclick = (e) => { const v = e.target.dataset.v; if (!v) return; S.coin = v; S.exp = null; S.level = null; $("oCoin").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === v)); loadOptions(); };
$("oExp").onchange = (e) => { S.exp = +e.target.value; S.level = null; renderOptions(); };
const askProb = () => { const v = parseFloat($("oLvl").value.replace(/[,$\s]/g, "")); if (v > 0) { S.level = v; renderOptions(); $("oLvl").blur(); } };
$("oGo").onclick = askProb; $("oLvl").onkeydown = (e) => e.key === "Enter" && askProb();

// ================================================================ track record (published snapshot)
async function loadSnap() {
  const urls = WEB && location.hostname.endsWith("github.io") ? ["../data/snapshot.json"] : [SITE + "data/snapshot.json"];
  for (const u of urls) { try { S.snap = await getJSON(u, 20000); console.info("tessera:snapshot", u); return true; } catch (_) { /* next */ } }
  if (!S.snap && window.TESSERA_SNAPSHOT) { S.snap = window.TESSERA_SNAPSHOT; S.snapBundled = true; console.info("tessera:snapshot bundled"); }
  return false;
}
async function refreshSnap() {          // the bundled copy is a fallback: keep trying for the latest
  if (await loadSnap()) { S.snapBundled = false; renderList(); if (S.tab === "record") renderRecord(); }
}
function renderRecord() {
  const s = S.snap; if (!s) { $("rSub").textContent = "Snapshot unavailable offline."; return; }
  const st = s.trades.stats, val = s.validation, nv = val.filter((v) => v.validated).length;
  const d = (ms) => new Date(ms).toISOString().slice(0, 10);
  $("rSub").textContent = (S.snapBundled ? "Offline copy · " : "") + `${s.symbols.length} markets · ${d(s.window.from)} → ${d(s.window.to)} · ${s.window.bars.toLocaleString()} bars · published ${d(s.generated)}`;
  $("rKpi").innerHTML = [["Return", sgn(st.return_pct) + "%", `${usd(st.net_pnl, 2)} on $10,000 paper`], ["Trades", st.trades, `win rate ${pct(st.win_rate)} · PF ${st.profit_factor.toFixed(2)}`],
    ["Max drawdown", usd(st.max_drawdown, 0), `fees paid ${usd(st.fees, 0)}`], ["Validated markets", `${nv} / ${val.length}`, "skill interval above zero"]]
    .map(([k, v, x]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${x}</div></div>`).join("");
  plot($("rEq"), { xFmt: (t) => new Date(t).toISOString().slice(5, 10), tipX: (t) => new Date(t).toISOString().slice(0, 16).replace("T", " "), yFmt: (v) => "$" + Math.round(v).toLocaleString(),
    series: [{ label: "equity", color: C.brass, kind: "area", pts: s.trades.equity }] });
  const lo = Math.min(0, ...val.map((v) => v.lo)), hi = Math.max(...val.map((v) => v.hi)), X = (v) => ((v - lo) / (hi - lo)) * 100;
  $("rVal").innerHTML = val.slice().sort((a, b) => b.skill - a.skill).map((v) => `<div class="vrow"><b>${short(v.symbol)}${v.validated ? " <i>◆</i>" : ""}</b><div class="t"><div class="z" style="left:${X(0)}%"></div><div class="ci" style="left:${X(v.lo)}%;width:${X(v.hi) - X(v.lo)}%"></div><div class="pt" style="left:${X(v.skill)}%;background:${v.validated ? C.up : C.t3}"></div></div><span>${sgn(v.skill * 100)}%</span></div>`).join("");
  const e = s.evolution;
  $("rEvo").innerHTML = e ? `<p style="margin:0 0 8px">Champion <b style="color:var(--brass-2)">${e.champion.id}</b> · ${e.champion.label}</p><div class="lin">${e.lineage.slice(-5).reverse().map((x) => `<div><b>${x.event.toUpperCase()}</b> ${x.id}${x.change ? " · " + x.change : ""}</div>`).join("")}</div><p class="note">${e.tested} challengers tested; one is promoted only when a paired bootstrap beats the champion at a Bonferroni-corrected level.</p>` : "";
  $("rLedger").innerHTML = s.ledger ? `<p style="margin:0 0 6px">${s.ledger.blocks} hash-chained blocks. Any edit to a past forecast or trade breaks the chain.</p><div class="hash">head ${s.ledger.head}</div>` : `<p class="note">No ledger in this snapshot.</p>`;
}

// ================================================================ tiny canvas plotter with touch tooltips
const DPR = Math.min(3, window.devicePixelRatio || 1);
function plot(cv, o) {
  cv._o = o; draw(cv);
  if (!cv._wired) { cv._wired = true;
    const mv = (e) => { const r = cv.getBoundingClientRect(), p = e.touches ? e.touches[0] : e; cv._hx = p.clientX - r.left; draw(cv); tipAt(cv, p.clientX, p.clientY); };
    const end = () => { cv._hx = null; draw(cv); $("tip").style.display = "none"; };
    cv.addEventListener("pointerdown", mv); cv.addEventListener("pointermove", (e) => e.buttons || e.pointerType === "mouse" ? mv(e) : 0);
    cv.addEventListener("pointerup", () => setTimeout(end, 1600)); cv.addEventListener("pointerleave", end); }
}
function draw(cv) {
  const o = cv._o, h = +cv.getAttribute("height"), w = cv.getBoundingClientRect().width; if (!w) return;
  cv.width = w * DPR; cv.height = h * DPR; cv.style.height = h + "px";
  const x = cv.getContext("2d"); x.setTransform(DPR, 0, 0, DPR, 0, 0);
  const all = o.series.flatMap((s) => s.pts.flatMap((q) => (q.length > 2 ? [[q[0], q[1]], [q[0], q[2]]] : [q]))).filter((q) => q[1] != null && isFinite(q[1]));
  if (!all.length) { x.fillStyle = C.t3; x.font = "13px IBM Plex Sans"; x.textAlign = "center"; x.fillText("no data", w / 2, h / 2); return; }
  const p = { l: 44, r: 8, t: 8, b: 22 };
  let xl = Math.min(...all.map((q) => q[0])), xh = Math.max(...all.map((q) => q[0])), lo = Math.min(...all.map((q) => q[1])), hi = Math.max(...all.map((q) => q[1]));
  if (hi - lo < 1e-12) { hi += 1; lo -= 1; } const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  const X = (v) => p.l + ((v - xl) / (xh - xl || 1)) * (w - p.l - p.r), Y = (v) => h - p.b - ((v - lo) / (hi - lo)) * (h - p.t - p.b);
  cv._X = X; cv._Xi = (px) => xl + ((px - p.l) / (w - p.l - p.r)) * (xh - xl);
  x.font = "10px IBM Plex Mono, monospace"; x.textAlign = "right"; x.textBaseline = "middle"; x.lineWidth = 1;
  for (const t of ticks(lo, hi, 4)) { x.strokeStyle = C.line; x.beginPath(); x.moveTo(p.l, Y(t)); x.lineTo(w - p.r, Y(t)); x.stroke(); x.fillStyle = C.t3; x.fillText(o.yFmt(t), p.l - 5, Y(t)); }
  x.textAlign = "center"; x.textBaseline = "top";
  for (const t of ticks(xl, xh, Math.max(2, Math.floor(w / 90)))) { const xx = X(t); if (xx > p.l + 10 && xx < w - p.r - 10) x.fillText(o.xFmt(t), xx, h - p.b + 6); }
  for (const r of o.refs || []) { x.strokeStyle = C.t3; x.setLineDash([3, 4]); x.beginPath(); x.moveTo(X(r.x), p.t); x.lineTo(X(r.x), h - p.b); x.stroke(); x.setLineDash([]); x.fillStyle = C.t2; x.textAlign = "left"; x.fillText(r.label, X(r.x) + 4, p.t); }
  for (const s of o.series) {
    const pts = s.pts.filter((q) => q[1] != null && isFinite(q[1]));
    if (s.kind === "range") { x.strokeStyle = s.color; x.lineWidth = 2; for (const q of pts) { x.beginPath(); x.moveTo(X(q[0]), Y(q[1])); x.lineTo(X(q[0]), Y(q[2])); x.stroke(); } continue; }
    if (s.kind === "dots") { for (const q of pts) { x.beginPath(); x.arc(X(q[0]), Y(q[1]), 2.6, 0, 7); x.fillStyle = s.color; x.fill(); } continue; }
    x.beginPath(); pts.forEach((q, i) => (i ? x.lineTo(X(q[0]), Y(q[1])) : x.moveTo(X(q[0]), Y(q[1]))));
    if (s.kind === "area") { x.lineTo(X(pts[pts.length - 1][0]), h - p.b); x.lineTo(X(pts[0][0]), h - p.b); x.closePath();
      const g = x.createLinearGradient(0, p.t, 0, h - p.b); g.addColorStop(0, s.color + "55"); g.addColorStop(1, s.color + "05"); x.fillStyle = g; x.fill();
      x.beginPath(); pts.forEach((q, i) => (i ? x.lineTo(X(q[0]), Y(q[1])) : x.moveTo(X(q[0]), Y(q[1])))); }
    x.strokeStyle = s.color; x.lineWidth = s.kind === "line" ? 1.4 : 2; x.lineJoin = "round"; x.stroke();
  }
  if (cv._hx != null) { x.strokeStyle = C.t3; x.setLineDash([3, 3]); x.beginPath(); x.moveTo(cv._hx, p.t); x.lineTo(cv._hx, h - p.b); x.stroke(); x.setLineDash([]); }
}
function tipAt(cv, cx, cy) {
  const o = cv._o; if (!cv._Xi) return; const xv = cv._Xi(cv._hx); let html = "", seen = new Set();
  for (const s of o.series) { if (seen.has(s.label)) continue; let b = null, d = Infinity; for (const q of s.pts) { const dd = Math.abs(q[0] - xv); if (dd < d) { d = dd; b = q; } }
    if (b && Math.abs(cv._X(b[0]) - cv._hx) < 24) { seen.add(s.label); if (!html) html = `<div>${o.tipX ? o.tipX(b[0]) : b[0]}</div>`; html += `<div class="r"><span>${s.label}</span>${b.length > 2 ? o.yFmt(b[1]) + "–" + o.yFmt(b[2]) : o.yFmt(b[1])}</div>`; } }
  const t = $("tip"); if (!html) { t.style.display = "none"; return; }
  t.innerHTML = html; t.style.display = "block"; t.style.left = Math.max(8, Math.min(innerWidth - t.offsetWidth - 8, cx - t.offsetWidth / 2)) + "px"; t.style.top = Math.max(60, cy - t.offsetHeight - 18) + "px";
}
function ticks(lo, hi, n) { const span = hi - lo, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0))), err = step0 / mag;
  const step = mag * (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1), out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(v); return out; }

// ================================================================ navigation
const TABS = ["markets", "options", "record", "more"];
function go(tab, arg) { const h = "#" + tab + (arg ? "/" + arg : ""); if (location.hash !== h) location.hash = h; else route(); }
function route() {
  const [tab, arg] = (location.hash.slice(1) || "markets").split("/");
  S.tab = ["detail", ...TABS].includes(tab) ? tab : "markets";
  if (S.tab === "detail") { if (!arg) S.tab = "markets"; else S.sym = arg; }
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === "t-" + S.tab));
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.t === (S.tab === "detail" ? "markets" : S.tab)));
  window.scrollTo(0, 0); $("tip").style.display = "none";
  if (S.tab === "detail") renderDetail();
  if (S.tab === "options" && (!S.opt || Date.now() - S.opt.t > 30e3)) loadOptions(); else if (S.tab === "options") renderOptions();
  if (S.tab === "record") renderRecord();
}
$("tabs").onclick = (e) => { const b = e.target.closest("button"); if (b) go(b.dataset.t); };
window.addEventListener("hashchange", route);
window.addEventListener("resize", () => document.querySelectorAll("canvas").forEach((c) => c._o && draw(c)));
document.addEventListener("visibilitychange", () => { if (!document.hidden) { pollQuotes(); if (S.tab === "options") loadOptions(); } });

// "Your Tessera": remembered server URL, opened outside the app
const srv = localStorage.getItem("tessera.server"); if (srv) $("srv").value = srv;
$("srvGo").onclick = () => { let u = $("srv").value.trim(); if (!u) return; if (!/^https?:\/\//.test(u)) u = "https://" + u;
  try { new URL(u); } catch (_) { return alert("That doesn't look like a web address."); }
  localStorage.setItem("tessera.server", u); window.open(u, "_blank", "noopener"); };
$("ver").textContent = `Version ${VERSION} · ${WEB ? "web app" : "native app"}`;

window.addEventListener("error", (e) => console.error("tessera:error", e.message));
(async function boot() {
  route();
  await loadSnap();
  pollQuotes();
  renderList();
  if (S.tab === "record") renderRecord();
  if (S.tab === "detail") renderDetail();
  setInterval(() => { if (!document.hidden && (S.tab === "markets" || S.tab === "detail")) pollQuotes(); }, 5000);
  setInterval(() => { if (!document.hidden && S.tab === "options") loadOptions(); }, 30000);
  setInterval(() => { if (!document.hidden && (!S.snap || S.snapBundled)) refreshSnap(); }, 45000);
  if (WEB && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
