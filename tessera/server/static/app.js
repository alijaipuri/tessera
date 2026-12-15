/* Tessera dashboard: zero-dependency canvas rendering. */
"use strict";

const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const C = {
  s1: css("--series-1"), s2: css("--series-2"), s3: css("--series-3"), s4: css("--series-4"),
  text: css("--text-primary"), muted: css("--text-secondary"), dim: css("--text-dim"),
  line: css("--line"), line2: css("--line-2"), surface: css("--surface-1"), good: css("--good"), crit: css("--critical"),
};
const $ = (id) => document.getElementById(id);
const DPR = Math.min(2, window.devicePixelRatio || 1);
const FONT = '10px "JetBrains Mono", ui-monospace, monospace';

// ------------------------------------------------------------ formatting
const fmtUSD = (v, d = 0) => (v < 0 ? "−$" : "$") + Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtAxis = (v) => { const a = Math.abs(v); return fmtNum(v, a === 0 || a >= 100 ? 0 : a >= 10 ? 1 : 2); };
const fmtUSDAxis = (v) => { const a = Math.abs(v); return fmtUSD(v, a === 0 || a >= 100 ? 0 : 2); };
const fmtNum = (v, d = 2) => (v == null || !isFinite(v) ? "—" : (v < 0 ? "−" : "") + Math.abs(v).toFixed(d));
const fmtNs = (ns) => (ns >= 1e6 ? (ns / 1e6).toFixed(1) + "ms" : ns >= 1e3 ? (ns / 1e3).toFixed(ns >= 1e4 ? 0 : 1) + "µs" : Math.round(ns) + "ns");
const fmtUs = (us) => (us >= 1000 ? (us / 1000).toFixed(us >= 10000 ? 0 : 1) + " ms" : (us < 10 ? us.toFixed(1) : Math.round(us)) + " µs");
const signed = (v, f) => `<span class="delta ${v >= 0 ? "up" : "down"}">${v >= 0 ? "▲" : "▼"}</span>${f(v)}`;
const hexA = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };

// ------------------------------------------------------------ tooltip
const tip = $("tooltip");
function showTip(html, x, y) {
  tip.innerHTML = html; tip.style.display = "block";
  const r = tip.getBoundingClientRect();
  let lx = x + 14, ly = y + 14;
  if (lx + r.width > innerWidth - 8) lx = x - r.width - 14;
  if (ly + r.height > innerHeight - 8) ly = y - r.height - 14;
  tip.style.left = lx + "px"; tip.style.top = ly + "px";
}
const hideTip = () => (tip.style.display = "none");
const tipRow = (color, label, val) => `<div class="r"><span><i style="background:${color}"></i>${label}</span><b>${val}</b></div>`;

function fit(canvas) {
  const r = canvas.getBoundingClientRect();
  const w = Math.max(20, r.width), h = Math.max(20, r.height);
  const W = Math.round(w * DPR), H = Math.round(h * DPR);
  if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}

function niceTicks(lo, hi, n = 5) {
  if (!(hi > lo)) { hi = lo + 1; }
  const span = hi - lo, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) || 10 * mag;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toPrecision(12));
  return out;
}

// ------------------------------------------------------------ line chart
class LineChart {
  constructor(canvas, opts) {
    this.c = canvas;
    this.o = Object.assign({ pad: { l: 54, r: 14, t: 8, b: 22 }, yFmt: (v) => fmtNum(v, 0), xFmt: (v) => v.toFixed(0),
      tipX: null, logX: false, logY: false, zero: true, markers: false, endLabels: false, area: false }, opts);
    this.x = []; this.ys = {}; this.hover = null;
    canvas.addEventListener("mousemove", (e) => this.onMove(e));
    canvas.addEventListener("mouseleave", () => { this.hover = null; hideTip(); this.draw(); });
  }
  set(x, ys) { this.x = x; this.ys = ys; }
  tx(v) { return this.o.logX ? Math.log10(v) : v; }
  ty(v) { return this.o.logY ? Math.log10(Math.max(v, 1e-9)) : v; }
  onMove(e) {
    if (!this.x.length || !this.geom) return;
    const r = this.c.getBoundingClientRect(), mx = e.clientX - r.left, g = this.geom;
    let best = 0, bd = Infinity;
    for (let i = 0; i < this.x.length; i++) { const d = Math.abs(g.X(this.x[i]) - mx); if (d < bd) { bd = d; best = i; } }
    this.hover = best; this.draw();
    const xf = this.o.tipX || this.o.xFmt;
    let html = `<div class="tt">${xf(this.x[best])}</div>`;
    for (const s of this.o.series) { const v = (this.ys[s.key] || [])[best]; if (v != null) html += tipRow(s.color, s.label, this.o.yFmt(v)); }
    showTip(html, e.clientX, e.clientY);
  }
  draw() {
    const { ctx, w, h } = fit(this.c), p = this.o.pad, o = this.o;
    const x = this.x; if (!x.length) return;
    let ylo = Infinity, yhi = -Infinity;
    for (const s of o.series) for (const v of this.ys[s.key] || []) { if (v == null || !isFinite(v)) continue; const t = this.ty(v); if (t < ylo) ylo = t; if (t > yhi) yhi = t; }
    if (!isFinite(ylo)) return;
    if (o.zero && !o.logY) { ylo = Math.min(ylo, 0); yhi = Math.max(yhi, 0); }
    if (yhi - ylo < 1e-9) { yhi += 1; ylo -= 1; }
    const padY = (yhi - ylo) * 0.08; ylo -= o.zero && ylo === 0 ? 0 : padY; yhi += padY;
    const xlo = this.tx(x[0]), xhi = this.tx(x[x.length - 1]) === xlo ? xlo + 1 : this.tx(x[x.length - 1]);
    const X = (v) => p.l + ((this.tx(v) - xlo) / (xhi - xlo)) * (w - p.l - p.r);
    const Y = (v) => h - p.b - ((this.ty(v) - ylo) / (yhi - ylo)) * (h - p.t - p.b);
    this.geom = { X, Y };
    ctx.font = FONT; ctx.lineWidth = 1;
    // grid + y labels
    const yt = o.logY ? niceTicks(Math.floor(ylo), Math.ceil(yhi), 4).filter((v) => Number.isInteger(v)) : niceTicks(ylo, yhi, 4);
    ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (const t of yt) {
      const yy = o.logY ? h - p.b - ((t - ylo) / (yhi - ylo)) * (h - p.t - p.b) : Y(t);
      if (yy < p.t - 1 || yy > h - p.b + 1) continue;
      ctx.strokeStyle = t === 0 && !o.logY ? C.line2 : C.line; ctx.beginPath(); ctx.moveTo(p.l, yy); ctx.lineTo(w - p.r, yy); ctx.stroke();
      ctx.fillStyle = C.muted; ctx.fillText(o.yFmt(o.logY ? Math.pow(10, t) : t), p.l - 6, yy);
    }
    // x labels
    ctx.textAlign = "center"; ctx.textBaseline = "top";
    const xs = o.xTicks || (o.logX ? x : niceTicks(x[0], x[x.length - 1], Math.max(2, Math.floor((w - p.l) / 90))));
    for (const t of xs) { const xx = X(t); if (xx < p.l - 2 || xx > w - p.r + 2) continue; ctx.fillStyle = C.muted; ctx.fillText(o.xFmt(t), xx, h - p.b + 6); }
    // series
    for (const s of o.series) {
      const ys = this.ys[s.key] || [];
      if (o.area && s.area) {
        ctx.beginPath(); let started = false;
        for (let i = 0; i < x.length; i++) { if (ys[i] == null) continue; const xx = X(x[i]), yy = Y(ys[i]); started ? ctx.lineTo(xx, yy) : (ctx.moveTo(xx, yy), (started = true)); }
        ctx.lineTo(X(x[x.length - 1]), Y(0)); ctx.lineTo(X(x[0]), Y(0)); ctx.closePath();
        ctx.fillStyle = hexA(s.color, 0.16); ctx.fill();
      }
      ctx.strokeStyle = s.color; ctx.lineWidth = 2; ctx.setLineDash(s.dash ? [5, 4] : []); ctx.lineJoin = "round";
      ctx.beginPath(); let started = false;
      for (let i = 0; i < x.length; i++) { if (ys[i] == null || !isFinite(ys[i])) continue; const xx = X(x[i]), yy = Y(ys[i]); started ? ctx.lineTo(xx, yy) : (ctx.moveTo(xx, yy), (started = true)); }
      ctx.stroke(); ctx.setLineDash([]);
      if (o.markers) for (let i = 0; i < x.length; i++) { if (ys[i] == null) continue; dot(ctx, X(x[i]), Y(ys[i]), 4, s.color); }
    }
    if (o.endLabels) {
      const labs = o.series.map((s) => { const ys = this.ys[s.key] || []; return { s, y: Y(ys[ys.length - 1] ?? 0) }; }).sort((a, b) => a.y - b.y);
      for (let i = 1; i < labs.length; i++) if (labs[i].y - labs[i - 1].y < 12) labs[i].y = labs[i - 1].y + 12;
      ctx.textAlign = "right"; ctx.textBaseline = "bottom";
      for (const l of labs) { ctx.fillStyle = C.text; ctx.fillText(l.s.label, w - p.r - 2, l.y - 3); }
    }
    if (this.hover != null) {
      const xx = X(x[this.hover]);
      ctx.strokeStyle = C.muted; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(xx, p.t); ctx.lineTo(xx, h - p.b); ctx.stroke(); ctx.setLineDash([]);
      for (const s of o.series) { const v = (this.ys[s.key] || [])[this.hover]; if (v != null) dot(ctx, xx, Y(v), 4, s.color); }
    }
  }
}
function dot(ctx, x, y, r, color) {
  ctx.beginPath(); ctx.arc(x, y, r + 2, 0, 7); ctx.fillStyle = C.surface; ctx.fill();
  ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fillStyle = color; ctx.fill();
}
function rrect(ctx, x, y, w, h, r) {
  r = Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
  ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h); ctx.fill();
}

// ------------------------------------------------------------ bar chart
class BarChart {
  constructor(canvas, opts) {
    this.c = canvas;
    this.o = Object.assign({ pad: { l: 46, r: 10, t: 8, b: 22 }, fmt: (v) => fmtNum(v, 2), color: () => C.s1, labelEvery: 1, horizontal: false, tipLabel: null }, opts);
    this.labels = []; this.vals = []; this.hover = null;
    canvas.addEventListener("mousemove", (e) => this.onMove(e));
    canvas.addEventListener("mouseleave", () => { this.hover = null; hideTip(); this.draw(); });
  }
  set(labels, vals) { this.labels = labels; this.vals = vals; }
  onMove(e) {
    if (!this.rects) return;
    const r = this.c.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    const i = this.rects.findIndex((b) => mx >= b.x0 && mx <= b.x1 && my >= b.y0 && my <= b.y1);
    this.hover = i >= 0 ? i : null; this.draw();
    if (i >= 0) showTip(`<div class="tt">${(this.o.tipLabel || ((l) => l))(this.labels[i], i)}</div>` + tipRow(this.o.color(this.vals[i], i), this.o.name || "value", this.o.fmt(this.vals[i])), e.clientX, e.clientY);
    else hideTip();
  }
  draw() {
    const { ctx, w, h } = fit(this.c), p = this.o.pad, v = this.vals, n = v.length;
    if (!n) return;
    ctx.font = FONT;
    let lo = Math.min(0, ...v), hi = Math.max(0, ...v); if (hi - lo < 1e-12) hi = lo + 1;
    this.rects = [];
    if (this.o.horizontal) {
      const bh = (h - p.t - p.b) / n, X = (x) => p.l + ((x - lo) / (hi - lo)) * (w - p.l - p.r);
      ctx.strokeStyle = C.line2; ctx.beginPath(); ctx.moveTo(X(0), p.t); ctx.lineTo(X(0), h - p.b); ctx.stroke();
      for (let i = 0; i < n; i++) {
        const y = p.t + i * bh + 1, x0 = X(Math.min(0, v[i])), x1 = X(Math.max(0, v[i]));
        ctx.fillStyle = this.hover === i ? this.o.color(v[i], i) : hexA(this.o.color(v[i], i), 0.85);
        rrect(ctx, x0, y, Math.max(1, x1 - x0), bh - 2, 4);
        ctx.fillStyle = C.muted; ctx.textAlign = "right"; ctx.textBaseline = "middle"; ctx.fillText(this.labels[i], p.l - 6, y + bh / 2 - 1);
        this.rects.push({ x0: p.l, x1: w - p.r, y0: y, y1: y + bh - 2 });
      }
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      for (const t of niceTicks(lo, hi, 4)) { ctx.fillStyle = C.muted; ctx.fillText(this.o.fmt(t), X(t), h - p.b + 6); }
      return;
    }
    const bw = (w - p.l - p.r) / n, Y = (y) => h - p.b - ((y - lo) / (hi - lo)) * (h - p.t - p.b);
    ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (const t of niceTicks(lo, hi, 4)) {
      ctx.strokeStyle = t === 0 ? C.line2 : C.line; ctx.beginPath(); ctx.moveTo(p.l, Y(t)); ctx.lineTo(w - p.r, Y(t)); ctx.stroke();
      ctx.fillStyle = C.muted; ctx.fillText(this.o.fmt(t), p.l - 6, Y(t));
    }
    ctx.textAlign = "center"; ctx.textBaseline = "top";
    for (let i = 0; i < n; i++) {
      const x = p.l + i * bw + 1, y0 = Y(Math.max(0, v[i])), y1 = Y(Math.min(0, v[i]));
      ctx.fillStyle = this.hover === i ? this.o.color(v[i], i) : hexA(this.o.color(v[i], i), 0.85);
      rrect(ctx, x, y0, Math.max(1, bw - 2), Math.max(1, y1 - y0), Math.min(4, bw / 3));
      if (i % this.o.labelEvery === 0) { ctx.fillStyle = C.muted; ctx.fillText(this.labels[i], x + bw / 2 - 1, h - p.b + 6); }
      this.rects.push({ x0: x, x1: x + bw, y0: p.t, y1: h - p.b });
    }
  }
}

// ------------------------------------------------------------ liquidity heatmap
function ramp(hex, steps = 40) {
  const n = parseInt(hex.slice(1), 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255, s = [11, 16, 32];
  const out = [];
  for (let i = 0; i < steps; i++) {
    const t = i / (steps - 1);
    const k = t < 0.75 ? t / 0.75 : 1, w = t < 0.75 ? 0 : (t - 0.75) / 0.25 * 0.45;   // last quarter blends toward white
    const R = s[0] + (r - s[0]) * k, G = s[1] + (g - s[1]) * k, B = s[2] + (b - s[2]) * k;
    out.push(`rgb(${Math.round(R + (255 - R) * w)},${Math.round(G + (255 - G) * w)},${Math.round(B + (255 - B) * w)})`);
  }
  return out;
}
class Heatmap {
  constructor(canvas) {
    this.c = canvas; this.cols = []; this.colW = 3; this.halfRange = 16; this.center = null; this.qmax = 2000;
    this.bidRamp = ramp(C.s1); this.askRamp = ramp(C.s2); this.hover = null;
    canvas.addEventListener("mousemove", (e) => this.onMove(e));
    canvas.addEventListener("mouseleave", () => { this.hover = null; hideTip(); });
  }
  push(f) {
    const lv = new Map();
    for (const [p, q] of f.depth.bids) lv.set(p, q);
    for (const [p, q] of f.depth.asks) lv.set(p, -q);
    this.cols.push({ t: f.t, clock: f.clock, lv, mid: f.mid, fv: f.fv, mmb: f.mm.bid && f.mm.bid.px, mma: f.mm.ask && f.mm.ask.px,
      prints: f.prints, news: f.news });
    const maxCols = Math.ceil((this.c.clientWidth || 1200) / this.colW) + 2;
    if (this.cols.length > maxCols) this.cols.splice(0, this.cols.length - maxCols);
    // adaptive colour scale: 90th percentile of visible level sizes
    if (this.cols.length % 10 === 0) {
      const qs = []; for (const c of this.cols.slice(-60)) for (const v of c.lv.values()) qs.push(Math.abs(v));
      qs.sort((a, b) => a - b); if (qs.length) this.qmax = Math.max(500, qs[Math.floor(qs.length * 0.9)]);
    }
    if (f.mid != null) this.center = this.center == null ? f.mid : this.center + (f.mid - this.center) * 0.08;
  }
  onMove(e) {
    const r = this.c.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    const g = this.geom; if (!g) return;
    const ci = Math.floor((mx - g.x0) / this.colW), col = this.cols[ci];
    if (!col) { hideTip(); return; }
    const px = Math.round(g.P(my)), q = col.lv.get(px);
    let html = `<div class="tt">${col.clock} · $${(px / 100).toFixed(2)}</div>`;
    html += q ? tipRow(q > 0 ? C.s1 : C.s2, q > 0 ? "bid depth" : "ask depth", Math.abs(q).toLocaleString() + " sh") : tipRow(C.line2, "depth", "—");
    if (col.mid != null) html += tipRow(C.text, "mid", "$" + (col.mid / 100).toFixed(3));
    html += tipRow(C.s3, "fair value", "$" + (col.fv / 100).toFixed(3));
    if (col.mmb != null || col.mma != null) html += tipRow(C.s4, "our quotes", `${col.mmb != null ? (col.mmb / 100).toFixed(2) : "—"} / ${col.mma != null ? (col.mma / 100).toFixed(2) : "—"}`);
    showTip(html, e.clientX, e.clientY);
  }
  draw() {
    const { ctx, w, h } = fit(this.c);
    if (this.center == null) return;
    const lo = Math.round(this.center) - this.halfRange, hi = Math.round(this.center) + this.halfRange;
    const rows = hi - lo + 1, rh = h / rows, cw = this.colW;
    const x0 = w - this.cols.length * cw - 56;
    const Y = (p) => (hi - p + 0.5) * rh;
    this.geom = { x0, P: (y) => hi - y / rh + 0.5 };
    // price grid + labels
    ctx.font = FONT; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    for (let p = lo; p <= hi; p++) {
      if (p % 5 === 0) { ctx.strokeStyle = C.line; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(0, Y(p)); ctx.lineTo(w - 56, Y(p)); ctx.stroke();
        ctx.fillStyle = C.muted; ctx.fillText((p / 100).toFixed(2), w - 50, Y(p)); }
    }
    const qmax = this.qmax, nb = this.bidRamp.length;
    for (let i = 0; i < this.cols.length; i++) {
      const col = this.cols[i], x = x0 + i * cw;
      for (const [p, q] of col.lv) {
        if (p < lo || p > hi) continue;
        const k = Math.min(nb - 1, Math.floor(Math.pow(Math.min(1, Math.abs(q) / qmax), 0.6) * (nb - 1)));
        ctx.fillStyle = q > 0 ? this.bidRamp[k] : this.askRamp[k];
        ctx.fillRect(x, Y(p) - rh / 2 + 0.5, cw, rh - 1);
      }
    }
    const line = (key, color, width, dash) => {
      ctx.strokeStyle = color; ctx.lineWidth = width; ctx.setLineDash(dash || []); ctx.beginPath(); let s = false;
      for (let i = 0; i < this.cols.length; i++) { const v = this.cols[i][key]; if (v == null) { s = false; continue; } const x = x0 + i * cw + cw / 2, y = Y(v);
        s ? ctx.lineTo(x, y) : (ctx.moveTo(x, y), (s = true)); }
      ctx.stroke(); ctx.setLineDash([]);
    };
    // our quotes
    ctx.fillStyle = C.s4;
    for (let i = 0; i < this.cols.length; i++) {
      const c = this.cols[i], x = x0 + i * cw;
      if (c.mmb != null) ctx.fillRect(x, Y(c.mmb) + rh / 2 - 3, cw, 2.5);
      if (c.mma != null) ctx.fillRect(x, Y(c.mma) - rh / 2 + 0.5, cw, 2.5);
    }
    // news + trades
    let lastLabelX = -1e9;
    for (let i = 0; i < this.cols.length; i++) {
      const c = this.cols[i], x = x0 + i * cw + cw / 2;
      for (const [, j] of c.news || []) {
        ctx.strokeStyle = hexA(C.s3, 0.9); ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke(); ctx.setLineDash([]);
        if (x - lastLabelX > 64) {
          ctx.fillStyle = C.text; ctx.textAlign = "center"; ctx.textBaseline = "top";
          ctx.fillText(`NEWS ${j > 0 ? "+" : "−"}${Math.abs(j).toFixed(1)}`, x, 4); lastLabelX = x;
        }
      }
      for (const [, side, px, q, mm] of c.prints || []) {
        if (px < lo || px > hi) continue;
        const r = Math.min(6, 1.6 + Math.sqrt(q / 100) * 1.1);
        ctx.beginPath(); ctx.arc(x, Y(px), r + 2, 0, 7); ctx.fillStyle = mm ? C.s4 : C.surface; ctx.fill();
        ctx.beginPath(); ctx.arc(x, Y(px), r, 0, 7); ctx.fillStyle = side > 0 ? C.s1 : C.s2; ctx.fill();
      }
    }
    // mid + hidden fair value on top, each with a surface halo so they read over the bubbles
    line("fv", C.surface, 4.5); line("fv", C.s3, 2, [6, 4]);
    line("mid", C.surface, 4); line("mid", C.text, 1.4);
    // live price tag
    const last = this.cols[this.cols.length - 1];
    if (last && last.mid != null) {
      const y = Y(last.mid); ctx.fillStyle = C.text; ctx.fillRect(w - 56, y - 8, 54, 16);
      ctx.fillStyle = C.surface; ctx.textAlign = "center"; ctx.font = 'bold 10px "JetBrains Mono", monospace'; ctx.fillText((last.mid / 100).toFixed(3), w - 29, y);
    }
  }
}

// ------------------------------------------------------------ quote geometry + calibration
function drawGeometry(canvas, f) {
  const { ctx, w, h } = fit(canvas), s = f.strat;
  if (f.mid == null || !s || s.reservation == null) return;
  const m = f.mid, span = 4, X = (p) => 10 + ((p - (m - span)) / (2 * span)) * (w - 20), yb = h - 20;
  ctx.font = FONT; ctx.textAlign = "center"; ctx.textBaseline = "top";
  ctx.strokeStyle = C.line2; ctx.beginPath(); ctx.moveTo(10, yb); ctx.lineTo(w - 10, yb); ctx.stroke();
  for (let p = Math.ceil(m - span); p <= m + span; p++) { ctx.fillStyle = C.dim; ctx.fillRect(X(p), yb - 3, 1, 6); ctx.fillStyle = C.muted; ctx.fillText(fmtNum(p - m, 1), X(p), yb + 5); }
  const bb = f.depth.bids[0], ba = f.depth.asks[0];
  const tickMark = (p, color, label, row) => { if (p == null) return; ctx.fillStyle = color; rrect(ctx, X(p) - 2, 16 + row * 22, 4, yb - 18 - row * 22, 2);
    ctx.fillStyle = C.text; ctx.fillText(label, X(p), 4 + row * 22); };
  if (bb) tickMark(bb[0], hexA(C.s1, 0.7), "bid", 0);
  if (ba) tickMark(ba[0], hexA(C.s2, 0.7), "ask", 0);
  // fair value
  ctx.strokeStyle = C.s3; ctx.lineWidth = 2; ctx.setLineDash([4, 3]); ctx.beginPath(); ctx.moveTo(X(f.fv), 30); ctx.lineTo(X(f.fv), yb); ctx.stroke(); ctx.setLineDash([]);
  // reservation & quote targets
  const yr = yb - 16;
  ctx.strokeStyle = C.s4; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(X(s.bid_target), yr); ctx.lineTo(X(s.ask_target), yr); ctx.stroke();
  dot(ctx, X(s.reservation), yr, 4, C.s4);
  for (const [k, lab] of [["bid", "MM bid"], ["ask", "MM ask"]]) {
    const q = f.mm[k]; if (!q) continue;
    ctx.fillStyle = C.s4; ctx.beginPath(); const x = X(q.px), y = yr - 12;
    ctx.moveTo(x, y - 5); ctx.lineTo(x + 5, y); ctx.lineTo(x, y + 5); ctx.lineTo(x - 5, y); ctx.fill();
  }
  // alpha arrow
  if (Math.abs(s.alpha) > 0.02) {
    const y = 26; ctx.strokeStyle = C.text; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(X(m), y); ctx.lineTo(X(m + s.alpha), y); ctx.stroke();
    const d = Math.sign(s.alpha); ctx.beginPath(); ctx.moveTo(X(m + s.alpha), y); ctx.lineTo(X(m + s.alpha) - d * 5, y - 3); ctx.lineTo(X(m + s.alpha) - d * 5, y + 3); ctx.fillStyle = C.text; ctx.fill();
    ctx.fillText("α", X(m + s.alpha / 2), y + 4);
  }
}
function drawCalibration(canvas, s) {
  const { ctx, w, h } = fit(canvas), p = { l: 40, r: 10, t: 8, b: 18 };
  const pts = (s && s.fit_points) || []; ctx.font = FONT;
  if (!pts.length) { ctx.fillStyle = C.muted; ctx.textAlign = "center"; ctx.fillText("calibrating… (needs ~30 trades)", w / 2, h / 2); return; }
  const xs = pts.map((q) => q[0]), lys = pts.map((q) => Math.log10(q[1]));
  const fitY = (d) => Math.log10(s.A) - (s.kappa * d) / Math.LN10;
  const xlo = 0, xhi = Math.max(...xs) + 0.5, ylo = Math.min(...lys, fitY(xhi)) - 0.2, yhi = Math.max(...lys, fitY(xlo)) + 0.2;
  const X = (x) => p.l + ((x - xlo) / (xhi - xlo)) * (w - p.l - p.r), Y = (y) => h - p.b - ((y - ylo) / (yhi - ylo)) * (h - p.t - p.b);
  ctx.textAlign = "right"; ctx.textBaseline = "middle";
  for (let t = Math.ceil(ylo); t <= yhi; t++) { ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(p.l, Y(t)); ctx.lineTo(w - p.r, Y(t)); ctx.stroke(); ctx.fillStyle = C.muted; ctx.fillText(String(+Math.pow(10, t).toPrecision(2)), p.l - 5, Y(t)); }
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  for (let t = 0; t <= xhi; t++) { ctx.fillStyle = C.muted; ctx.fillText(t + "t", X(t), h - p.b + 4); }
  ctx.strokeStyle = C.s4; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(X(xlo), Y(fitY(xlo))); ctx.lineTo(X(xhi), Y(fitY(xhi))); ctx.stroke();
  for (let i = 0; i < pts.length; i++) dot(ctx, X(xs[i]), Y(lys[i]), 4, C.s1);
}

// ------------------------------------------------------------ live state
const hist = { t: [], total: [], spread: [], rebates: [], inventory: [], pos: [] };
let lastHistT = -1, cfg = null, lastFrame = null, tapeRows = [];
const heat = new Heatmap($("heat"));
const pnlChart = new LineChart($("pnlChart"), {
  series: [{ key: "total", label: "total", color: C.s1 }, { key: "spread", label: "spread", color: C.s2 },
    { key: "rebates", label: "rebates", color: C.s3 }, { key: "inventory", label: "inventory", color: C.s4 }],
  yFmt: fmtUSDAxis, xFmt: (v) => fmtClock(v), endLabels: true, pad: { l: 58, r: 70, t: 8, b: 22 },
});
const invChart = new LineChart($("invChart"), {
  series: [{ key: "pos", label: "position (lots)", color: C.s4, area: true }], area: true,
  yFmt: fmtAxis, xFmt: (v) => fmtClock(v), pad: { l: 40, r: 10, t: 8, b: 22 },
});
const mkChart = new BarChart($("mkChart"), { fmt: (v) => fmtNum(v, 2), color: (v) => (v >= 0 ? C.s1 : C.s2), name: "markout (ticks)", tipLabel: (l) => "horizon " + l, pad: { l: 40, r: 8, t: 8, b: 18 } });
const latChart = new BarChart($("latChart"), { fmt: (v) => Math.round(v).toLocaleString(), color: () => C.s1, labelEvery: 6, name: "events",
  tipLabel: (l, i) => `${fmtNs(latEdges[i])} – ${fmtNs(latEdges[i + 1])}`, pad: { l: 40, r: 8, t: 8, b: 18 } });
let latEdges = [];
const fmtClock = (t) => { const s = Math.floor(t), hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60), ss = s % 60;
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`; };

function renderKPIs(f) {
  const s = f.stats || {};
  $("k-total").innerHTML = signed(f.pnl.total, (v) => fmtUSD(v, 0));
  $("k-spread").textContent = fmtUSD(f.pnl.spread);
  $("k-reb").textContent = fmtUSD(f.pnl.rebates);
  $("k-inv").textContent = fmtUSD(f.pnl.inventory);
  const lots = f.position / f.lot, max = cfg ? cfg.max_lots : 25;
  $("k-pos").innerHTML = `${fmtNum(lots, 0)}<small>/ ±${max} lots</small>`;
  const bar = $("k-posbar"), frac = Math.max(-1, Math.min(1, lots / max));
  bar.style.left = (frac < 0 ? 50 + frac * 50 : 50) + "%"; bar.style.width = Math.abs(frac) * 50 + "%";
  $("k-fills").innerHTML = `${(s.fills || 0).toLocaleString()}<small>${((s.volume || 0) / 1000).toFixed(1)}k sh</small>`;
  $("k-sharpe").textContent = s.sharpe_annualised != null ? fmtNum(s.sharpe_annualised, 1) : "—";
  $("k-dd").textContent = s.max_drawdown != null ? fmtUSD(s.max_drawdown) : "—";
  $("k-mk").innerHTML = s.markouts_ticks ? `${fmtNum(s.markouts_ticks[3], 3)}<small>ticks</small>` : "—";
  $("k-lat").innerHTML = f.lat && f.lat.p50 ? `${fmtNs(f.lat.p50)}<small>${fmtNs(f.lat.p99)}</small>` : "—";
}

function renderLadder(f) {
  const N = 13, bids = f.depth.bids.slice(0, N), asks = f.depth.asks.slice(0, N);
  const maxQ = Math.max(1, ...bids.map((r) => r[1]), ...asks.map((r) => r[1]));
  const fvp = Math.round(f.fv);
  const mmTag = (side, px) => { const q = f.mm[side]; return q && q.px === px ? `<span class="mmtag">◆${q.qty / 100}L q${(q.ahead / 100).toFixed(0)}</span>` : ""; };
  const row = (px, bq, aq, touch) => `<div class="lrow ${touch ? "touch" : ""}">
    <div class="mm l">${mmTag("bid", px)}</div>
    <div class="q bq">${bq ? `<b style="width:${(bq / maxQ) * 100}%"></b><span>${bq.toLocaleString()}</span>` : ""}</div>
    <div class="px">${(px / 100).toFixed(2)}</div>
    <div class="q aq">${aq ? `<b style="width:${(aq / maxQ) * 100}%"></b><span>${aq.toLocaleString()}</span>` : ""}</div>
    <div class="mm r">${mmTag("ask", px)}</div>${px === fvp ? '<span class="fvtag">◂ FV</span>' : ""}</div>`;
  let html = "";
  for (let i = asks.length - 1; i >= 0; i--) html += row(asks[i][0], 0, asks[i][1], i === 0);
  const spread = asks[0] && bids[0] ? asks[0][0] - bids[0][0] : null;
  html += `<div class="lspread">spread ${spread != null ? spread + " tick" + (spread > 1 ? "s" : "") : "—"} · mid ${f.mid != null ? (f.mid / 100).toFixed(3) : "—"}</div>`;
  for (let i = 0; i < bids.length; i++) html += row(bids[i][0], bids[i][1], 0, i === 0);
  $("ladder").innerHTML = html;
  $("restingTxt").textContent = `${f.resting} resting orders`;
}

function renderTape(f) {
  if (f.prints.length) {
    const fresh = f.prints.slice(-24).reverse().map(([rt, side, px, q, mm]) => ({ t: f.t + rt, side, px, q, mm, isNew: true }));
    tapeRows = fresh.concat(tapeRows.map((r) => ({ ...r, isNew: false }))).slice(0, 40);
  } else tapeRows.forEach((r) => (r.isNew = false));
  $("tape").innerHTML = tapeRows.map((r) => {
    const ms = String(Math.floor((r.t % 1) * 1000)).padStart(3, "0");
    return `<div class="trow ${r.isNew ? "new" : ""}"><span>${fmtClock(r.t)}.${ms}</span><span class="s" style="color:${r.side > 0 ? C.s1 : C.s2}">${r.side > 0 ? "▲" : "▼"}</span>
      <span class="p">${(r.px / 100).toFixed(2)}</span><span class="qq">${r.q.toLocaleString()}</span><span>${r.mm ? '<span class="badge">MM</span>' : ""}</span></div>`;
  }).join("");
}

function renderBrain(f) {
  const s = f.strat; if (!s || s.reservation == null) return;
  const m = (k, v, extra = "") => `<div class="metric"><div class="k">${k}</div><div class="v">${v}${extra}</div></div>`;
  $("brain").innerHTML =
    m("reservation − mid", fmtNum(s.reservation - f.mid, 3) + " t") + m("half-spread", fmtNum(s.half_spread, 3) + " t") +
    m("α forecast (1s)", fmtNum(s.alpha, 3) + " t") + m("news adj.", fmtNum(s.news_adj, 2) + " t") +
    m("σ̂ volatility", fmtNum(s.sigma, 3) + " t/√s") + m("κ̂ depth decay", fmtNum(s.kappa, 2) + " /t") +
    m("Â arrival rate", fmtNum(s.A, 1) + " /s") + m("c₂ inventory skew", fmtNum(s.c2, 4) + " t/lot") +
    m("RLS online R²", fmtNum(s.rls_r2, 3), `<small style="color:var(--text-dim)"> n=${s.rls_n}</small>`) +
    m("toxicity", fmtNum(s.toxicity, 2), `<div class="gauge"><span style="width:${Math.min(100, s.toxicity * 100)}%"></span></div>`);
  const w = s.rls_w || {}, keys = Object.keys(w).filter((k) => k !== "bias"), mx = Math.max(0.05, ...keys.map((k) => Math.abs(w[k])));
  $("wbars").innerHTML = keys.map((k) => { const v = w[k], frac = Math.abs(v) / mx * 50;
    return `<div class="wb"><span>${k}</span><div class="track"><span style="left:${v >= 0 ? 50 : 50 - frac}%;width:${frac}%;background:${v >= 0 ? C.s1 : C.s2}"></span></div><span class="wv">${fmtNum(v, 3)}</span></div>`; }).join("");
}

function onFrame(f) {
  lastFrame = f;
  $("clock").textContent = f.clock;
  $("status").classList.toggle("live", f.running);
  $("statusTxt").textContent = f.running ? `LIVE · ${f.speed}×` : "PAUSED";
  $("eps").innerHTML = `<b>${Math.round(f.eps).toLocaleString()}</b> events/s<br>${f.events.toLocaleString()} total`;
  if (f.running || !heat.cols.length) heat.push(f);
  if (f.t > lastHistT + 0.19) {
    lastHistT = f.t;
    hist.t.push(f.t); hist.total.push(f.pnl.total); hist.spread.push(f.pnl.spread); hist.rebates.push(f.pnl.rebates);
    hist.inventory.push(f.pnl.inventory); hist.pos.push(f.position / f.lot);
    if (hist.t.length > 4000) for (const k in hist) hist[k] = hist[k].filter((_, i) => i % 2 === 0);
  }
  if (!$("tab-live").classList.contains("active")) return;
  renderKPIs(f); renderLadder(f); renderTape(f); renderBrain(f);
  heat.draw();
  pnlChart.set(hist.t, hist); pnlChart.draw();
  invChart.set(hist.t, hist); invChart.draw();
  if (f.stats && f.stats.markouts_ticks && cfg) { mkChart.set(cfg.markout_h.map((h) => h + "s"), f.stats.markouts_ticks); mkChart.draw(); }
  if (f.lat && f.lat.hist) { latEdges = f.lat.edges; latChart.set(f.lat.edges.slice(0, -1).map((e) => fmtNs(e)), f.lat.hist); latChart.draw(); }
  drawGeometry($("geoChart"), f); drawCalibration($("calChart"), f.strat);
}

// ------------------------------------------------------------ controls
const SLIDERS = [
  { g: "STRATEGY" },
  { key: "gamma", label: "γ risk aversion", min: 0.005, max: 2, log: true, fmt: (v) => v.toFixed(3) },
  { key: "quote_lots", label: "quote size (lots)", min: 1, max: 10, step: 1, fmt: (v) => v.toFixed(0) },
  { key: "max_lots", label: "inventory limit (lots)", min: 2, max: 60, step: 1, fmt: (v) => "±" + v.toFixed(0) },
  { key: "tox_widen", label: "toxicity spread widening", min: 0, max: 4, step: 0.1, fmt: (v) => v.toFixed(1) + "×" },
  { key: "latency_us", label: "round-trip latency", min: 1, max: 20000, log: true, fmt: fmtUs },
  { key: "alpha_mode", label: "alpha model", select: ["online", "microprice", "none"] },
  { key: "use_news", label: "react to public news", toggle: true },
  { g: "MARKET REGIME" },
  { key: "toxicity", label: "informed flow (toxicity)", min: 0, max: 5, step: 0.1, fmt: (v) => v.toFixed(1) + "×" },
  { key: "sigma", label: "private volatility σ", min: 0.05, max: 1.5, step: 0.05, fmt: (v) => v.toFixed(2) + " t/√s" },
  { key: "jump_rate", label: "public news rate", min: 0, max: 2, step: 0.05, fmt: (v) => v.toFixed(2) + " /s" },
  { key: "n_snipers", label: "latency-arb snipers", min: 0, max: 8, step: 1, fmt: (v) => v.toFixed(0) },
  { key: "sniper_latency_us", label: "sniper reaction time", min: 60, max: 20000, log: true, fmt: fmtUs },
];
let ws = null;
const send = (m) => ws && ws.readyState === 1 && ws.send(JSON.stringify(m));

function buildControls() {
  const box = $("sliders"); box.innerHTML = "";
  for (const s of SLIDERS) {
    if (s.g) { box.insertAdjacentHTML("beforeend", `<div class="group-title">${s.g}</div>`); continue; }
    const v = cfg[s.key];
    if (s.select) {
      box.insertAdjacentHTML("beforeend", `<div class="slider"><label>${s.label}</label><select id="sl-${s.key}">${s.select.map((o) => `<option ${o === v ? "selected" : ""}>${o}</option>`).join("")}</select></div>`);
      $("sl-" + s.key).onchange = (e) => send({ cmd: "set", key: s.key, value: e.target.value });
      continue;
    }
    if (s.toggle) {
      box.insertAdjacentHTML("beforeend", `<div class="slider"><label>${s.label}</label><button class="btn ${v ? "on" : ""}" id="sl-${s.key}">${v ? "ON" : "OFF"}</button></div>`);
      $("sl-" + s.key).onclick = (e) => { const on = !e.target.classList.contains("on"); e.target.classList.toggle("on", on); e.target.textContent = on ? "ON" : "OFF"; send({ cmd: "set", key: s.key, value: on }); };
      continue;
    }
    const toPos = (x) => (s.log ? (Math.log(x / s.min) / Math.log(s.max / s.min)) * 1000 : x);
    const fromPos = (p) => (s.log ? s.min * Math.pow(s.max / s.min, p / 1000) : +p);
    const attrs = s.log ? `min="0" max="1000" step="1"` : `min="${s.min}" max="${s.max}" step="${s.step}"`;
    box.insertAdjacentHTML("beforeend", `<div class="slider"><label for="sl-${s.key}">${s.label}</label><output id="o-${s.key}">${s.fmt(v)}</output>
      <input type="range" id="sl-${s.key}" ${attrs} value="${toPos(v)}"></div>`);
    const el = $("sl-" + s.key);
    el.oninput = () => ($("o-" + s.key).textContent = s.fmt(fromPos(el.value)));
    el.onchange = () => send({ cmd: "set", key: s.key, value: fromPos(el.value) });
  }
  const seg = $("speedSeg"); seg.innerHTML = "";
  for (const sp of [0.5, 1, 2, 5, 10, 25]) {
    const b = document.createElement("button"); b.textContent = sp + "×"; b.className = sp === cfg.speed ? "on" : "";
    b.onclick = () => { send({ cmd: "speed", value: sp }); [...seg.children].forEach((c) => c.classList.toggle("on", c === b)); };
    seg.appendChild(b);
  }
  syncButtons();
}
function syncButtons() {
  [...$("speedSeg").children].forEach((c) => c.classList.toggle("on", c.textContent === cfg.speed + "×"));
  $("btnPlay").textContent = cfg.running ? "❚❚ PAUSE" : "▶ PLAY";
  $("btnMM").classList.toggle("on", cfg.mm); $("btnMM").textContent = cfg.mm ? "◆ MM ON" : "◇ MM OFF";
}
$("btnPlay").onclick = () => send({ cmd: cfg.running ? "pause" : "play" });
$("btnMM").onclick = () => send({ cmd: "mm", on: !cfg.mm });
$("btnReset").onclick = () => send({ cmd: "reset" });
document.querySelectorAll("[data-shock]").forEach((b) => (b.onclick = () => send({ cmd: "shock", ticks: +b.dataset.shock })));

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === "frame") onFrame(m);
    else if (m.type === "init") {
      cfg = m.config; buildControls();
      const qs = new URLSearchParams(location.search);
      if (qs.get("speed") && !connect.applied) { connect.applied = true; send({ cmd: "speed", value: +qs.get("speed") }); }
      for (const k in hist) hist[k] = []; heat.cols = []; heat.center = null; lastHistT = -1; tapeRows = [];
    } else if (m.type === "config") { cfg = m.config; syncButtons(); }
    else if (m.type === "busy") { $("statusTxt").textContent = "AT CAPACITY"; }
  };
  ws.onclose = (ev) => {
    $("status").classList.remove("live");
    if (ev.code === 4401) { $("statusTxt").textContent = "SIGN IN REQUIRED"; setTimeout(() => (location.href = "/"), 1200); return; }
    if (ev.code === 4403) { $("statusTxt").textContent = "NOT ALLOWED"; return; }
    $("statusTxt").textContent = ev.code === 4429 ? "AT CAPACITY · RETRYING" : "RECONNECTING";
    setTimeout(connect, ev.code === 4429 ? 10000 : 1500);
  };
}
connect();

// ------------------------------------------------------------ tabs + reports
let reports = null;
const reportCharts = [];
document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = async () => {
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + b.dataset.tab));
  hideTip();
  history.replaceState(null, "", "#" + b.dataset.tab);
  if (b.dataset.tab !== "live") {
    if (!reports) { reports = await (await fetch("/api/reports")).json(); renderReports(); }
    requestAnimationFrame(() => reportCharts.forEach((c) => c.draw()));
  }
}));
window.addEventListener("resize", () => { reportCharts.forEach((c) => c.draw()); if (lastFrame) onFrame(lastFrame); });

const EMPTY = (what) => `<div class="empty">No ${what} report yet.<br>Generate everything with<br><br><code>python -m tessera demo</code><br><br>then reload this page.</div>`;
const panel = (span, title, body, cls = "") => `<div class="panel ${span} ${cls}"><h3>${title}</h3>${body}</div>`;
function chartIn(id, Klass, opts, x, ys) { const c = new Klass($(id), opts); c.set(x, ys); reportCharts.push(c); return c; }
const legend = (items) => `<span class="legend">${items.map(([c, l]) => `<span><i style="background:${c}"></i>${l}</span>`).join("")}</span>`;

function renderReports() {
  for (const [fn, key] of [[renderResearch, "research"], [renderLatency, "latency"], [renderBacktest, "backtest"]]) {
    try { fn(reports[key]); } catch (e) { console.error(e); $(key).innerHTML = `<div class="empty">Could not render the ${key} report: ${e.message}</div>`; }
  }
}

function renderResearch(r) {
  const el = $("research"); if (!r) { el.innerHTML = EMPTY("research"); return; }
  const hs = Object.keys(r.models);
  let best = { ic: -1 };
  for (const h of hs) for (const m of ["ridge", "gbm"]) if (r.models[h][m].ic > best.ic) best = { ...r.models[h][m], h, m };
  const rows = hs.flatMap((h) => ["ridge", "gbm"].map((m) => { const s = r.models[h][m];
    return `<tr><td>${h} · ${m}</td><td>${fmtNum(s.r2_oos, 3)}</td><td>${fmtNum(s.ic, 3)}</td><td>${fmtNum(s.rank_ic, 3)}</td><td>${(s.hit_rate * 100).toFixed(1)}%</td><td>${(s.tradeable_frac * 100).toFixed(1)}%</td><td>${(s.tradeable_hit_rate * 100).toFixed(1)}%</td></tr>`; })).join("");
  el.innerHTML = `<div class="rgrid">
    ${panel("span3", "DATASET", `<div class="big">${r.n_samples.toLocaleString()}<small> samples</small></div><div class="note">${r.sample_ms} ms grid · ${r.folds}-fold walk-forward · embargo ${r.embargo_samples} samples · source <code>${r.source}</code></div>`)}
    ${panel("span3", "BEST OUT-OF-SAMPLE IC", `<div class="big">${fmtNum(best.ic, 3)}<small> ${best.h} · ${best.m}</small></div><div class="note">Hit rate ${(best.hit_rate * 100).toFixed(1)}% · R² ${fmtNum(best.r2_oos, 3)}</div>`)}
    ${panel("span6", "WHAT THIS SHOWS", `<div class="note">Microstructure state (book imbalance, microprice, order-flow imbalance, trade flow) predicts the next <b>0.1–2 s</b> of mid-price moves. Predictability <b>decays with horizon</b>, and the tree model <b>overfits</b> at long horizons (negative OOS R²) while staying competitive at short ones, which is why the live strategy uses a <b>linear model learned online</b>. The money column is <b>hit rate when |forecast| &gt; half-spread</b>: that's the only signal you can trade after paying the spread.</div>`)}
    ${panel("span6 chart-h", `OUT-OF-SAMPLE IC BY HORIZON ${legend([[C.s1, "ridge"], [C.s2, "gbm"]])}`, `<canvas id="r-ic"></canvas>`)}
    ${panel("span6 chart-h", `UNIVARIATE FEATURE IC · 1s HORIZON ${legend([[C.s1, "positive"], [C.s2, "negative"]])}`, `<canvas id="r-feat"></canvas>`)}
    ${panel("span6 chart-h", "REALISED 1s MOVE BY FORECAST DECILE (TICKS)", `<canvas id="r-dec"></canvas>`)}
    ${panel("span6 chart-h", "RIDGE COEFFICIENTS · STANDARDISED · 1s", `<canvas id="r-coef"></canvas>`)}
    ${panel("span12", "WALK-FORWARD RESULTS · TABLE VIEW", `<table class="data"><tr><th>HORIZON · MODEL</th><th>R² OOS</th><th>IC</th><th>RANK IC</th><th>HIT RATE</th><th>|F|&gt;½SPREAD</th><th>HIT | TRADEABLE</th></tr>${rows}</table>`)}
  </div>`;
  chartIn("r-ic", LineChart, { series: [{ key: "ridge", label: "ridge", color: C.s1 }, { key: "gbm", label: "gbm", color: C.s2 }], markers: true, logX: true,
    xFmt: (v) => v + "s", yFmt: (v) => fmtNum(v, 2), xTicks: r.horizons_s, endLabels: true, pad: { l: 46, r: 50, t: 10, b: 22 } },
    r.horizons_s, { ridge: hs.map((h) => r.models[h].ridge.ic), gbm: hs.map((h) => r.models[h].gbm.ic) });
  const fv = r.features.map((f) => r.feature_ic[f]["1.0s"]);
  chartIn("r-feat", BarChart, { horizontal: true, color: (v) => (v >= 0 ? C.s1 : C.s2), fmt: (v) => fmtNum(v, 2), name: "IC", pad: { l: 80, r: 12, t: 6, b: 20 } }, r.features, fv);
  chartIn("r-dec", BarChart, { color: (v) => (v >= 0 ? C.s1 : C.s2), fmt: (v) => fmtNum(v, 2), name: "mean move (ticks)", tipLabel: (l) => "decile " + l }, [...Array(10)].map((_, i) => i + 1), r.deciles_1s.real);
  const cf = r.features.map((f) => r.ridge_coefs_1s[f]);
  chartIn("r-coef", BarChart, { horizontal: true, color: (v) => (v >= 0 ? C.s1 : C.s2), fmt: (v) => fmtNum(v, 2), name: "coef", pad: { l: 80, r: 12, t: 6, b: 20 } }, r.features, cf);
}

function renderLatency(r) {
  const el = $("latency"); if (!r) { el.innerHTML = EMPTY("latency"); return; }
  const f = r.feed, m = r.matching;
  const pct = (s) => ["p50", "p90", "p99", "p99.9", "max"].map((k) => `<td>${fmtNs(s[k])}</td>`).join("");
  const types = { A: "Add order", E: "Execute", X: "Partial cancel", D: "Delete", U: "Replace", C: "Exec w/ price" };
  const trows = Object.entries(f.per_type).map(([k, s]) => `<tr><td>${k} · ${types[k] || k}</td><td>${s.n.toLocaleString()}</td>${pct(s)}</tr>`).join("");
  const mrows = Object.entries(m.per_op).map(([k, s]) => `<tr><td>${k}</td><td>${s.n.toLocaleString()}</td>${pct(s)}</tr>`).join("");
  el.innerHTML = `<div class="rgrid">
    ${panel("span3", "FEED HANDLER THROUGHPUT", `<div class="big">${(f.throughput.msgs_per_sec / 1e6).toFixed(2)}M<small> msgs/s</small></div><div class="note">${f.throughput.messages.toLocaleString()} ITCH messages in ${f.throughput.seconds.toFixed(2)} s · pure Python</div>`)}
    ${panel("span3", "TICK → BOOK · p50 / p99", `<div class="big">${fmtNs(f.all.p50)}<small> / ${fmtNs(f.all.p99)}</small></div><div class="note">decode + L3 book update per message · p99.9 ${fmtNs(f.all["p99.9"])}</div>`)}
    ${panel("span3", "MATCHING ENGINE · p50 / p99", `<div class="big">${fmtNs(m.all.p50)}<small> / ${fmtNs(m.all.p99)}</small></div><div class="note">${m.ops.toLocaleString()} random ops · ${m.resting_orders.toLocaleString()} resting orders</div>`)}
    ${panel("span3", "MACHINE", `<div class="note">${r.machine.platform}<br>Python ${r.machine.python} · ${r.machine.processor}<br>source <code>${r.source}</code></div>`)}
    ${panel("span6 chart-h", "FEED HANDLER LATENCY DISTRIBUTION · LOG BINS", `<canvas id="l-feed"></canvas>`)}
    ${panel("span6 chart-h", "MATCHING ENGINE LATENCY DISTRIBUTION · LOG BINS", `<canvas id="l-match"></canvas>`)}
    ${panel("span6", "PER MESSAGE TYPE · TABLE VIEW", `<table class="data"><tr><th>TYPE</th><th>N</th><th>P50</th><th>P90</th><th>P99</th><th>P99.9</th><th>MAX</th></tr>${trows}</table>`)}
    ${panel("span6", "PER MATCHING OP · TABLE VIEW", `<table class="data"><tr><th>OP</th><th>N</th><th>P50</th><th>P90</th><th>P99</th><th>P99.9</th><th>MAX</th></tr>${mrows}</table>
      <div class="note" style="margin-top:10px">Tail latency (p99.9, max) is dominated by the Python GC and dict resizing, not the algorithm. This is exactly what a C++ core with pre-allocated pools and no heap on the hot path fixes (see README roadmap).</div>`)}
  </div>`;
  for (const [id, d, col] of [["l-feed", f, C.s1], ["l-match", m, C.s2]]) {
    const e = d.hist.edges;
    chartIn(id, BarChart, { color: () => col, labelEvery: 8, name: "count", fmt: (v) => Math.round(v).toLocaleString(), tipLabel: (l, i) => `${fmtNs(e[i])} – ${fmtNs(e[i + 1])}`, pad: { l: 56, r: 10, t: 8, b: 22 } },
      e.slice(0, -1).map((x) => fmtNs(x)), d.hist.counts);
  }
}

function renderBacktest(r) {
  const el = $("backtest"); if (!r) { el.innerHTML = EMPTY("backtest"); return; }
  const h = r.headline.stats, ac = r.alpha_compare, ls = r.latency_sweep, ts = r.toxicity_sweep;
  const modes = ["none", "microprice", "online"], mcol = { none: C.s2, microprice: C.s3, online: C.s1 };
  const lift = ((ac.online.pnl_mean / ac.none.pnl_mean - 1) * 100).toFixed(0);
  const lFast = ls[0], lSlow = ls[ls.length - 1];
  const tLast = ts[ts.length - 1], t0 = ts[0];
  const arows = modes.map((m) => `<tr><td>${m}</td><td>${fmtUSD(ac[m].pnl_mean)}</td><td>${fmtNum(ac[m].sharpe_mean, 0)}</td>${Object.values(ac[m].markouts_mean).map((v) => `<td>${fmtNum(v, 3)}</td>`).join("")}</tr>`).join("");
  const hz = Object.keys(ac.online.markouts_mean);
  el.innerHTML = `<div class="rgrid">
    ${panel("span3", "HEADLINE RUN · 30 MIN", `<div class="big">${fmtUSD(h.pnl_total)}</div><div class="note">Sharpe (ann.) ${fmtNum(h.sharpe_annualised, 0)} · ${h.fills.toLocaleString()} fills · ${(h.volume / 1e3).toFixed(0)}k shares · max DD ${fmtUSD(h.max_drawdown)}</div>`)}
    ${panel("span9", "KEY FINDINGS", `<div class="note">
      <div class="find"><span class="n">01</span><span><b>Alpha buys fill quality:</b> the online model lifts the 1s markout from ${fmtNum(ac.none.markouts_mean["1.0"], 3)} to ${fmtNum(ac.online.markouts_mean["1.0"], 3)} ticks/share. In the default regime P&amp;L is ${Math.abs(lift) < 5 ? "about even" : lift > 0 ? "higher" : "lower"} (${lift > 0 ? "+" : ""}${lift}%) because it trades less; under ${tLast.toxicity}× toxic flow it keeps ${fmtUSD(tLast.online)} vs ${fmtUSD(tLast.none)} (${tLast.online >= tLast.none ? "+" : ""}${((tLast.online / tLast.none - 1) * 100).toFixed(0)}%).</span></div>
      <div class="find"><span class="n">02</span><span><b>Latency is alpha:</b> ${fmtUSD(lFast.pnl_mean)} at ${fmtUs(lFast.latency_us)} → ${fmtUSD(lSlow.pnl_mean)} at ${fmtUs(lSlow.latency_us)}. Once you are slower than the snipers' reaction time, stale quotes get picked off on every news event.</span></div>
      <div class="find"><span class="n">03</span><span><b>Adverse selection:</b> raising informed flow ${t0.toxicity}× → ${tLast.toxicity}× cuts naive P&amp;L ${fmtUSD(t0.none)} → ${fmtUSD(tLast.none)} as its 1s markout falls ${fmtNum(t0.none_markout_1s, 2)} → ${fmtNum(tLast.none_markout_1s, 2)} ticks.</span></div></div>`)}
    ${panel("span7 chart-h", `P&L DECOMPOSITION · HEADLINE RUN ${legend([[C.s1, "total"], [C.s2, "spread"], [C.s3, "rebates"], [C.s4, "inventory"]])}`, `<canvas id="b-dec"></canvas>`)}
    ${panel("span5 chart-h", `SAME MARKET, THREE ALPHA MODELS · TOTAL P&L ${legend(modes.map((m) => [mcol[m], m]))}`, `<canvas id="b-alpha"></canvas>`)}
    ${panel("span4 chart-h", "LATENCY SWEEP · MEAN P&L vs ROUND-TRIP", `<canvas id="b-lat"></canvas>`)}
    ${panel("span4 chart-h", `TOXICITY SWEEP · MEAN P&L ${legend([[C.s2, "no alpha"], [C.s1, "online alpha"]])}`, `<canvas id="b-tox"></canvas>`)}
    ${panel("span4 chart-h", `MARKOUT CURVES ${legend(modes.map((m) => [mcol[m], m]))}`, `<canvas id="b-mk"></canvas>`)}
    ${panel("span12", "ALPHA COMPARISON · MEAN OVER SEEDS · TABLE VIEW", `<table class="data"><tr><th>ALPHA</th><th>P&L</th><th>SHARPE</th>${hz.map((x) => `<th>MARKOUT ${x}s</th>`).join("")}</tr>${arows}</table>`)}
  </div>`;
  const c = r.headline.curve;
  chartIn("b-dec", LineChart, { series: [{ key: "total", label: "total", color: C.s1 }, { key: "spread", label: "spread", color: C.s2 }, { key: "reb", label: "rebates", color: C.s3 }, { key: "inv", label: "inventory", color: C.s4 }],
    yFmt: (v) => fmtUSD(v), xFmt: (v) => (v / 60).toFixed(0) + "m", tipX: (v) => (v / 60).toFixed(1) + " min", endLabels: true, pad: { l: 60, r: 70, t: 8, b: 22 } },
    c.map((q) => q[0]), { total: c.map((q) => q[1]), spread: c.map((q) => q[2]), reb: c.map((q) => q[3]), inv: c.map((q) => q[4]) });
  const ca = ac.online.curve;
  const ys = {}; for (const m of modes) ys[m] = ac[m].curve.map((q) => q[1]);
  chartIn("b-alpha", LineChart, { series: modes.map((m) => ({ key: m, label: m, color: mcol[m] })), yFmt: (v) => fmtUSD(v), xFmt: (v) => (v / 60).toFixed(0) + "m",
    tipX: (v) => (v / 60).toFixed(1) + " min", endLabels: true, pad: { l: 60, r: 80, t: 8, b: 22 } }, ca.map((q) => q[0]), ys);
  chartIn("b-lat", LineChart, { series: [{ key: "p", label: "mean P&L", color: C.s1 }], markers: true, logX: true, xTicks: ls.map((q) => q.latency_us),
    xFmt: (v) => (v >= 1000 ? v / 1000 + "ms" : v + "µs"), yFmt: (v) => fmtUSD(v), pad: { l: 56, r: 14, t: 10, b: 22 } }, ls.map((q) => q.latency_us), { p: ls.map((q) => q.pnl_mean) });
  chartIn("b-tox", LineChart, { series: [{ key: "none", label: "no alpha", color: C.s2 }, { key: "online", label: "online alpha", color: C.s1 }], markers: true,
    xFmt: (v) => v + "×", xTicks: ts.map((q) => q.toxicity), yFmt: (v) => fmtUSD(v), pad: { l: 56, r: 14, t: 10, b: 22 } }, ts.map((q) => q.toxicity), { none: ts.map((q) => q.none), online: ts.map((q) => q.online) });
  const mk = {}; for (const m of modes) mk[m] = hz.map((x) => ac[m].markouts_mean[x]);
  const hi = hz.map((_, i) => i);   // evenly spaced categorical horizons
  chartIn("b-mk", LineChart, { series: modes.map((m) => ({ key: m, label: m, color: mcol[m] })), markers: true, xFmt: (i) => +hz[i] + "s", xTicks: hi,
    tipX: (i) => "horizon " + +hz[i] + "s", yFmt: (v) => fmtNum(v, 2), zero: true, pad: { l: 44, r: 14, t: 10, b: 22 } }, hi, mk);
}

// deep-link to a tab: /#research, /#latency, /#backtest
if (location.hash) { const b = document.querySelector(`.tabs button[data-tab="${location.hash.slice(1)}"]`); if (b) b.click(); }
