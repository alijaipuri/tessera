/* Small canvas chart kit for the terminal's analytics screens. Every chart has hover tooltips. */
"use strict";
const CV = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const COL = {
  up: CV("--up"), down: CV("--down"), logit: CV("--m-logit"), gbm: CV("--m-gbm"), base: CV("--m-base"),
  text: CV("--text"), t2: CV("--text-2"), t3: CV("--text-3"), line: CV("--line"), line2: CV("--line-2"), panel: CV("--panel"), warn: CV("--warn"), brass: CV("--brass"),
};
const DPR = Math.min(2, window.devicePixelRatio || 1);
const CFONT = '10.5px "IBM Plex Mono", ui-monospace, monospace';
const SFONT = '11px "IBM Plex Sans", -apple-system, sans-serif';

const tipEl = () => document.getElementById("tip");
function showTip(html, x, y) {
  const t = tipEl(); t.innerHTML = html; t.style.display = "block";
  const r = t.getBoundingClientRect();
  let lx = x + 14, ly = y + 14;
  if (lx + r.width > innerWidth - 6) lx = x - r.width - 14;
  if (ly + r.height > innerHeight - 6) ly = y - r.height - 14;
  t.style.left = lx + "px"; t.style.top = ly + "px";
}
function hideTip() { tipEl().style.display = "none"; }
const tipRow = (c, l, v) => `<div class="r"><span>${c ? `<i style="background:${c}"></i>` : ""}${l}</span><b>${v}</b></div>`;
const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };

function fitCanvas(c) {
  const r = c.getBoundingClientRect();
  const w = Math.max(20, r.width), h = Math.max(20, r.height);
  if (c.width !== Math.round(w * DPR) || c.height !== Math.round(h * DPR)) { c.width = Math.round(w * DPR); c.height = Math.round(h * DPR); }
  const ctx = c.getContext("2d"); ctx.setTransform(DPR, 0, 0, DPR, 0, 0); ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}
function ticks(lo, hi, n = 5) {
  if (!(hi > lo)) hi = lo + 1;
  const span = hi - lo, s0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(s0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) || 10 * mag;
  const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toPrecision(10));
  return out;
}
function rr(ctx, x, y, w, h, r) { r = Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2)); ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, h, Math.min(r, 2)) : ctx.rect(x, y, w, h); ctx.fill(); }
function dotAt(ctx, x, y, r, c) { ctx.beginPath(); ctx.arc(x, y, r + 2, 0, 7); ctx.fillStyle = COL.panel; ctx.fill(); ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fillStyle = c; ctx.fill(); }
function hover(canvas, onMove) {
  canvas.addEventListener("mousemove", (e) => { const r = canvas.getBoundingClientRect(); onMove(e.clientX - r.left, e.clientY - r.top, e); });
  canvas.addEventListener("mouseleave", () => { hideTip(); onMove(null); });
}
const charts = [];
window.addEventListener("resize", () => charts.forEach((c) => c.isConnected() && c.draw()));

// ------------------------------------------------------------------ axes helper
function frame(ctx, w, h, p, ylo, yhi, yFmt, xTicks) {
  const Y = (v) => h - p.b - ((v - ylo) / (yhi - ylo)) * (h - p.t - p.b);
  ctx.font = CFONT; ctx.textAlign = "right"; ctx.textBaseline = "middle"; ctx.lineWidth = 1;
  for (const t of ticks(ylo, yhi, 4)) {
    ctx.strokeStyle = Math.abs(t) < 1e-12 ? COL.line2 : COL.line; ctx.beginPath(); ctx.moveTo(p.l, Y(t)); ctx.lineTo(w - p.r, Y(t)); ctx.stroke();
    ctx.fillStyle = COL.t3; ctx.fillText(yFmt(t), p.l - 6, Y(t));
  }
  return Y;
}

// ------------------------------------------------------------------ line chart
class Line {
  constructor(canvas, o) {
    this.c = canvas; this.o = Object.assign({ p: { l: 52, r: 14, t: 10, b: 24 }, yFmt: (v) => v.toFixed(2), xFmt: (v) => v, zero: false, markers: false, refs: [] }, o);
    this.x = []; this.ys = {}; this.hi = null; charts.push(this);
    hover(canvas, (mx) => { this.hi = mx == null ? null : this.nearest(mx); this.draw(); if (mx != null && this.hi != null) this.tip(); });
    this.c.addEventListener("mousemove", (e) => { this.ev = e; });
  }
  isConnected() { return this.c.isConnected && this.c.offsetParent !== null; }
  set(x, ys) { this.x = x; this.ys = ys; this.draw(); return this; }
  nearest(mx) { if (!this.X) return null; let b = null, d = 1e9; this.x.forEach((v, i) => { const dd = Math.abs(this.X(v) - mx); if (dd < d) { d = dd; b = i; } }); return b; }
  tip() {
    const o = this.o, i = this.hi; let h = `<div class="tt">${(o.tipX || o.xFmt)(this.x[i])}</div>`;
    for (const s of o.series) { const v = (this.ys[s.key] || [])[i]; if (v != null && isFinite(v)) h += tipRow(s.color, s.label, o.yFmt(v)); }
    if (this.ev) showTip(h, this.ev.clientX, this.ev.clientY);
  }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c), o = this.o, p = o.p, x = this.x;
    if (!x.length) { ctx.fillStyle = COL.t3; ctx.font = SFONT; ctx.textAlign = "center"; ctx.fillText(o.empty || "no data yet", w / 2, h / 2); return; }
    let lo = Infinity, hi = -Infinity;
    for (const s of o.series) for (const v of this.ys[s.key] || []) if (v != null && isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    for (const r of o.refs) { lo = Math.min(lo, r.v); hi = Math.max(hi, r.v); }
    if (o.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (!isFinite(lo)) return; if (hi - lo < 1e-12) { hi += 1; lo -= 1; }
    const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    const xl = x[0], xh = x[x.length - 1] === x[0] ? x[0] + 1 : x[x.length - 1];
    const X = (v) => p.l + ((v - xl) / (xh - xl)) * (w - p.l - p.r); this.X = X;
    const Y = frame(ctx, w, h, p, lo, hi, o.yFmt);
    ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillStyle = COL.t3;
    const xt = o.xTicks || ticks(xl, xh, Math.max(2, Math.floor((w - p.l) / 110)));
    for (const t of xt) { const xx = X(t); if (xx >= p.l - 1 && xx <= w - p.r + 1) ctx.fillText(o.xFmt(t), xx, h - p.b + 7); }
    for (const r of o.refs) { ctx.strokeStyle = r.color; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(p.l, Y(r.v)); ctx.lineTo(w - p.r, Y(r.v)); ctx.stroke(); ctx.setLineDash([]);
      if (r.label) { ctx.fillStyle = COL.t2; ctx.textAlign = "right"; ctx.textBaseline = "bottom"; ctx.fillText(r.label, w - p.r - 2, Y(r.v) - 3); } }
    for (const s of o.series) {
      const ys = this.ys[s.key] || [];
      if (s.area) { ctx.beginPath(); let st = false; ys.forEach((v, i) => { if (v == null) return; st ? ctx.lineTo(X(x[i]), Y(v)) : (ctx.moveTo(X(x[i]), Y(v)), (st = true)); });
        ctx.lineTo(X(xh), Y(Math.max(lo, 0))); ctx.lineTo(X(xl), Y(Math.max(lo, 0))); ctx.closePath();
        const g = ctx.createLinearGradient(0, p.t, 0, h - p.b); g.addColorStop(0, rgba(s.color, 0.28)); g.addColorStop(1, rgba(s.color, 0.02)); ctx.fillStyle = g; ctx.fill(); }
      ctx.strokeStyle = s.color; ctx.lineWidth = 2; ctx.setLineDash(s.dash ? [5, 4] : []); ctx.lineJoin = "round"; ctx.beginPath(); let st = false;
      ys.forEach((v, i) => { if (v == null || !isFinite(v)) { st = false; return; } st ? ctx.lineTo(X(x[i]), Y(v)) : (ctx.moveTo(X(x[i]), Y(v)), (st = true)); });
      ctx.stroke(); ctx.setLineDash([]);
      if (o.markers) ys.forEach((v, i) => v != null && isFinite(v) && dotAt(ctx, X(x[i]), Y(v), 4, s.color));
    }
    if (this.hi != null) {
      const xx = X(x[this.hi]); ctx.strokeStyle = COL.t3; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(xx, p.t); ctx.lineTo(xx, h - p.b); ctx.stroke(); ctx.setLineDash([]);
      for (const s of o.series) { const v = (this.ys[s.key] || [])[this.hi]; if (v != null && isFinite(v)) dotAt(ctx, xx, Y(v), 4, s.color); }
    }
  }
}

// ------------------------------------------------------------------ bar chart (optional CI whiskers)
class Bars {
  constructor(canvas, o) {
    this.c = canvas; this.o = Object.assign({ p: { l: 52, r: 12, t: 10, b: 26 }, fmt: (v) => v.toFixed(3), color: (v) => (v >= 0 ? COL.up : COL.down), labelEvery: 1, horizontal: false }, o);
    this.d = []; this.hi = null; charts.push(this);
    hover(canvas, (mx, my, e) => { if (mx == null) { this.hi = null; this.draw(); return; }
      const i = (this.rects || []).findIndex((r) => mx >= r[0] && mx <= r[1] && my >= r[2] && my <= r[3]);
      this.hi = i >= 0 ? i : null; this.draw();
      if (i >= 0) { const d = this.d[i]; let h = `<div class="tt">${d.tip || d.label}</div>` + tipRow(this.o.color(d.v, d), this.o.name || "value", this.o.fmt(d.v));
        if (d.lo != null) h += tipRow(null, "90% CI", `${this.o.fmt(d.lo)} … ${this.o.fmt(d.hi)}`); if (d.n != null) h += tipRow(null, "n", d.n.toLocaleString());
        showTip(h, e.clientX, e.clientY); } else hideTip(); });
  }
  isConnected() { return this.c.isConnected && this.c.offsetParent !== null; }
  set(d) { this.d = d.filter((x) => x.v != null && isFinite(x.v)); this.draw(); return this; }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c), o = this.o, p = o.p, d = this.d;
    if (!d.length) { ctx.fillStyle = COL.t3; ctx.font = SFONT; ctx.textAlign = "center"; ctx.fillText(o.empty || "no data yet", w / 2, h / 2); return; }
    let lo = Math.min(0, ...d.map((x) => (x.lo != null ? x.lo : x.v))), hi = Math.max(0, ...d.map((x) => (x.hi != null ? x.hi : x.v)));
    if (o.refs) for (const r of o.refs) { lo = Math.min(lo, r.v); hi = Math.max(hi, r.v); }
    if (hi - lo < 1e-12) hi = lo + 1; const pad = (hi - lo) * 0.06; hi += pad; if (lo < 0) lo -= pad;
    this.rects = []; ctx.font = CFONT;
    if (o.horizontal) {
      const bh = (h - p.t - p.b) / d.length, X = (v) => p.l + ((v - lo) / (hi - lo)) * (w - p.l - p.r);
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      for (const t of ticks(lo, hi, 4)) { ctx.strokeStyle = COL.line; ctx.beginPath(); ctx.moveTo(X(t), p.t); ctx.lineTo(X(t), h - p.b); ctx.stroke(); ctx.fillStyle = COL.t3; ctx.fillText(o.fmt(t), X(t), h - p.b + 7); }
      ctx.strokeStyle = COL.t3; ctx.beginPath(); ctx.moveTo(X(0), p.t); ctx.lineTo(X(0), h - p.b); ctx.stroke();
      d.forEach((x, i) => { const y = p.t + i * bh + 2, bhh = Math.min(16, bh - 4), yc = y + (bh - 4) / 2;
        ctx.fillStyle = this.hi === i ? o.color(x.v, x) : rgba(o.color(x.v, x), 0.8);
        rr(ctx, X(Math.min(0, x.v)), yc - bhh / 2, Math.max(1.5, Math.abs(X(x.v) - X(0))), bhh, 3);
        if (x.lo != null) { ctx.strokeStyle = COL.text; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(X(x.lo), yc); ctx.lineTo(X(x.hi), yc); ctx.moveTo(X(x.lo), yc - 4); ctx.lineTo(X(x.lo), yc + 4); ctx.moveTo(X(x.hi), yc - 4); ctx.lineTo(X(x.hi), yc + 4); ctx.stroke(); ctx.lineWidth = 1; }
        ctx.fillStyle = COL.t2; ctx.textAlign = "right"; ctx.textBaseline = "middle"; ctx.font = SFONT; ctx.fillText(x.label, p.l - 8, yc); ctx.font = CFONT;
        this.rects.push([p.l, w - p.r, y, y + bh - 2]); });
      return;
    }
    const Y = frame(ctx, w, h, p, lo, hi, o.fmt), bw = (w - p.l - p.r) / d.length;
    if (o.refs) for (const r of o.refs) { ctx.strokeStyle = r.color; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(p.l, Y(r.v)); ctx.lineTo(w - p.r, Y(r.v)); ctx.stroke(); ctx.setLineDash([]); }
    ctx.textAlign = "center"; ctx.textBaseline = "top";
    d.forEach((x, i) => { const x0 = p.l + i * bw + 1, y0 = Y(Math.max(0, x.v)), y1 = Y(Math.min(0, x.v)), bww = Math.max(1, bw - 2);
      ctx.fillStyle = this.hi === i ? o.color(x.v, x) : rgba(o.color(x.v, x), 0.8);
      rr(ctx, x0, y0, bww, Math.max(1.5, y1 - y0), Math.min(4, bw / 3));
      if (x.lo != null) { const xc = x0 + bww / 2; ctx.strokeStyle = COL.text; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(xc, Y(x.lo)); ctx.lineTo(xc, Y(x.hi)); ctx.moveTo(xc - 3, Y(x.lo)); ctx.lineTo(xc + 3, Y(x.lo)); ctx.moveTo(xc - 3, Y(x.hi)); ctx.lineTo(xc + 3, Y(x.hi)); ctx.stroke(); ctx.lineWidth = 1; }
      if (i % o.labelEvery === 0) { ctx.fillStyle = COL.t3; ctx.fillText(x.label, x0 + bww / 2, h - p.b + 7); }
      this.rects.push([x0, x0 + bw, p.t, h - p.b]); });
  }
}

// ------------------------------------------------------------------ reliability diagram
class Reliability {
  constructor(canvas) { this.c = canvas; this.s = []; this.pts = []; charts.push(this);
    hover(canvas, (mx, my, e) => { if (mx == null) return hideTip();
      let b = null, d = 14; for (const pt of this.pts) { const dd = Math.hypot(pt.x - mx, pt.y - my); if (dd < d) { d = dd; b = pt; } }
      if (b) showTip(`<div class="tt">${b.name}</div>` + tipRow(b.color, "mean forecast", (b.p * 100).toFixed(1) + "%") + tipRow(null, "observed freq.", (b.y * 100).toFixed(1) + "%") + tipRow(null, "forecasts", b.n.toLocaleString()), e.clientX, e.clientY);
      else hideTip(); }); }
  isConnected() { return this.c.isConnected && this.c.offsetParent !== null; }
  set(series) { this.s = series; this.draw(); return this; }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c), p = { l: 44, r: 14, t: 10, b: 28 };
    let mx = 0.05; for (const s of this.s) for (const b of s.bins || []) mx = Math.max(mx, b.p, b.y);
    mx = Math.min(1, Math.ceil((mx + 0.02) * 10) / 10);
    const X = (v) => p.l + (v / mx) * (w - p.l - p.r), Y = (v) => h - p.b - (v / mx) * (h - p.t - p.b);
    ctx.font = CFONT; ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (const t of ticks(0, mx, 4)) { ctx.strokeStyle = COL.line; ctx.beginPath(); ctx.moveTo(p.l, Y(t)); ctx.lineTo(w - p.r, Y(t)); ctx.stroke(); ctx.fillStyle = COL.t3; ctx.fillText((t * 100).toFixed(0) + "%", p.l - 6, Y(t)); }
    ctx.textAlign = "center"; ctx.textBaseline = "top"; for (const t of ticks(0, mx, 4)) ctx.fillText((t * 100).toFixed(0) + "%", X(t), h - p.b + 7);
    ctx.fillStyle = COL.t3; ctx.fillText("forecast probability →", (p.l + w - p.r) / 2, h - 11);
    ctx.strokeStyle = COL.t3; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(X(0), Y(0)); ctx.lineTo(X(mx), Y(mx)); ctx.stroke(); ctx.setLineDash([]);
    this.pts = [];
    for (const s of this.s) {
      const bins = (s.bins || []).filter((b) => b.n >= 5); if (!bins.length) continue;
      ctx.strokeStyle = s.color; ctx.lineWidth = 2; ctx.setLineDash(s.dash ? [5, 4] : []); ctx.beginPath();
      bins.forEach((b, i) => (i ? ctx.lineTo(X(b.p), Y(b.y)) : ctx.moveTo(X(b.p), Y(b.y)))); ctx.stroke(); ctx.setLineDash([]);
      const nmax = Math.max(...bins.map((b) => b.n));
      for (const b of bins) { const r = 3 + 4 * Math.sqrt(b.n / nmax); dotAt(ctx, X(b.p), Y(b.y), r, s.color); this.pts.push({ x: X(b.p), y: Y(b.y), ...b, name: s.name, color: s.color }); }
    }
  }
}

// ------------------------------------------------------------------ forest plot (skill with CI per row)
class Forest {
  constructor(canvas) { this.c = canvas; this.d = []; charts.push(this);
    hover(canvas, (mx, my, e) => { if (mx == null) return hideTip(); const i = Math.floor((my - 8) / this.rh); const d = this.d[i];
      if (d && mx > 0) showTip(`<div class="tt">${d.label}${d.ok ? " · validated" : ""}</div>` + tipRow(d.ok ? COL.up : COL.base, "skill vs base", (d.v * 100).toFixed(2) + "%") + tipRow(null, "90% CI", `${(d.lo * 100).toFixed(2)}% … ${(d.hi * 100).toFixed(2)}%`) + tipRow(null, "windows", d.n.toLocaleString()), e.clientX, e.clientY);
      else hideTip(); }); }
  isConnected() { return this.c.isConnected && this.c.offsetParent !== null; }
  set(d) { this.d = d.filter((x) => x.v != null && x.lo != null); this.draw(); return this; }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c), p = { l: 92, r: 16, t: 8, b: 26 }, d = this.d; if (!d.length) return;
    let lo = Math.min(0, ...d.map((x) => x.lo)), hi = Math.max(0, ...d.map((x) => x.hi)); const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    const X = (v) => p.l + ((v - lo) / (hi - lo)) * (w - p.l - p.r); this.rh = (h - p.t - p.b) / d.length;
    ctx.font = CFONT; ctx.textAlign = "center"; ctx.textBaseline = "top";
    for (const t of ticks(lo, hi, 5)) { ctx.strokeStyle = COL.line; ctx.beginPath(); ctx.moveTo(X(t), p.t); ctx.lineTo(X(t), h - p.b); ctx.stroke(); ctx.fillStyle = COL.t3; ctx.fillText((t * 100).toFixed(1) + "%", X(t), h - p.b + 7); }
    ctx.strokeStyle = COL.t2; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(X(0), p.t); ctx.lineTo(X(0), h - p.b); ctx.stroke(); ctx.lineWidth = 1;
    d.forEach((x, i) => { const y = p.t + (i + 0.5) * this.rh, c = x.ok ? COL.up : COL.base;
      ctx.strokeStyle = c; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.moveTo(X(x.lo), y); ctx.lineTo(X(x.hi), y); ctx.stroke(); ctx.lineWidth = 1;
      ctx.fillStyle = COL.panel; ctx.fillRect(X(x.v) - 6, y - 6, 12, 12); ctx.fillStyle = c; ctx.fillRect(X(x.v) - 4, y - 4, 8, 8);
      ctx.fillStyle = COL.text; ctx.textAlign = "right"; ctx.textBaseline = "middle"; ctx.font = SFONT; ctx.fillText((x.ok ? "✓ " : "") + x.label, p.l - 10, y); ctx.font = CFONT; });
  }
}

// ------------------------------------------------------------------ treemap (squarified)
function squarify(items, x, y, w, h) {
  const out = [], total = items.reduce((a, b) => a + b.w, 0); if (!total) return out;
  const scale = (w * h) / total; let rest = items.map((it) => ({ ...it, a: it.w * scale }));
  while (rest.length) {
    const short = Math.min(w, h); let row = [rest[0]], i = 1;
    const worst = (r) => { const s = r.reduce((a, b) => a + b.a, 0), mx = Math.max(...r.map((b) => b.a)), mn = Math.min(...r.map((b) => b.a)); return Math.max((short * short * mx) / (s * s), (s * s) / (short * short * mn)); };
    while (i < rest.length && worst(row.concat(rest[i])) <= worst(row)) row.push(rest[i++]);
    const s = row.reduce((a, b) => a + b.a, 0);
    if (w >= h) { const cw = s / h; let yy = y; for (const r of row) { const ch = r.a / cw; out.push({ ...r, x, y: yy, w: cw, h: ch }); yy += ch; } x += cw; w -= cw; }
    else { const ch = s / w; let xx = x; for (const r of row) { const cw = r.a / ch; out.push({ ...r, x: xx, y, w: cw, h: ch }); xx += cw; } y += ch; h -= ch; }
    rest = rest.slice(i);
  }
  return out;
}
function divColor(v, cap = 0.06) { // diverging: down red ← neutral gray → up teal
  const t = Math.max(-1, Math.min(1, v / cap)), g = [30, 38, 56];
  const e = t >= 0 ? [33, 120, 98] : [168, 66, 60], a = Math.pow(Math.abs(t), 0.75);
  return `rgb(${Math.round(g[0] + (e[0] - g[0]) * a)},${Math.round(g[1] + (e[1] - g[1]) * a)},${Math.round(g[2] + (e[2] - g[2]) * a)})`;
}
class Treemap {
  constructor(canvas, onClick) { this.c = canvas; this.items = []; this.cells = []; charts.push(this);
    hover(canvas, (mx, my, e) => { if (mx == null) return hideTip(); const c = this.cells.find((r) => mx >= r.x && mx <= r.x + r.w && my >= r.y && my <= r.y + r.h);
      if (c) showTip(`<div class="tt">${c.label}</div>` + tipRow(null, "last", fmtPx(c.last)) + tipRow(c.chg >= 0 ? COL.up : COL.down, "24h", (c.chg >= 0 ? "▲ +" : "▼ ") + (c.chg * 100).toFixed(2) + "%") + tipRow(null, "turnover", "$" + fmtBig(c.w)), e.clientX, e.clientY);
      else hideTip(); });
    canvas.addEventListener("click", (e) => { const r = canvas.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top; const c = this.cells.find((q) => mx >= q.x && mx <= q.x + q.w && my >= q.y && my <= q.y + q.h); if (c && onClick) onClick(c.sym); }); }
  isConnected() { return this.c.isConnected && this.c.offsetParent !== null; }
  set(items) { this.items = items; this.draw(); }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c);
    this.cells = squarify(this.items.slice().sort((a, b) => b.w - a.w), 0, 0, w, h);
    for (const c of this.cells) {
      ctx.fillStyle = divColor(c.chg); ctx.fillRect(c.x + 1, c.y + 1, c.w - 2, c.h - 2);
      if (c.w > 34 && c.h > 22) { ctx.fillStyle = "#f4efe3"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        const fs = Math.max(9, Math.min(15, Math.sqrt(c.w * c.h) / 6)); ctx.font = `500 ${fs}px "IBM Plex Sans", sans-serif`;
        ctx.fillText(c.label, c.x + c.w / 2, c.y + c.h / 2 - (c.h > 36 ? fs * 0.45 : 0));
        if (c.h > 36) { ctx.font = `400 ${fs * 0.78}px "IBM Plex Mono", monospace`; ctx.globalAlpha = 0.85; ctx.fillText((c.chg >= 0 ? "+" : "") + (c.chg * 100).toFixed(2) + "%", c.x + c.w / 2, c.y + c.h / 2 + fs * 0.65); ctx.globalAlpha = 1; } }
    }
  }
}

// ------------------------------------------------------------------ depth chart
function drawDepth(canvas, book) {
  const { ctx, w, h } = fitCanvas(canvas); if (!book || !book.bids.length || !book.asks.length) return;
  let cb = 0, ca = 0; const bids = book.bids.map(([p, q]) => [p, (cb += q)]), asks = book.asks.map(([p, q]) => [p, (ca += q)]);
  const lo = bids[bids.length - 1][0], hi = asks[asks.length - 1][0], mx = Math.max(cb, ca);
  const X = (p) => ((p - lo) / (hi - lo)) * w, Y = (q) => h - 4 - (q / mx) * (h - 12);
  for (const [pts, col] of [[bids, COL.up], [asks, COL.down]]) {
    ctx.beginPath(); ctx.moveTo(X(pts[0][0]), h); for (const [p, q] of pts) ctx.lineTo(X(p), Y(q)); ctx.lineTo(X(pts[pts.length - 1][0]), h); ctx.closePath();
    ctx.fillStyle = rgba(col, 0.18); ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.beginPath(); pts.forEach(([p, q], i) => (i ? ctx.lineTo(X(p), Y(q)) : ctx.moveTo(X(p), Y(q)))); ctx.stroke();
  }
}

// ------------------------------------------------------------------ formatting shared with term.js
function fmtPx(v) { if (v == null || !isFinite(v)) return "—"; const a = Math.abs(v); const d = a >= 1000 ? 2 : a >= 100 ? 2 : a >= 1 ? 4 : a >= 0.01 ? 5 : 7; return v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }); }
function fmtBig(v) { if (v == null) return "—"; const a = Math.abs(v); return a >= 1e9 ? (v / 1e9).toFixed(2) + "B" : a >= 1e6 ? (v / 1e6).toFixed(1) + "M" : a >= 1e3 ? (v / 1e3).toFixed(1) + "K" : v.toFixed(0); }

// ------------------------------------------------------------------ XY chart: each series has its own x (smiles, densities)
class XY {
  constructor(canvas, o) {
    this.c = canvas; this.o = Object.assign({ p: { l: 52, r: 14, t: 10, b: 24 }, yFmt: (v) => v.toFixed(2), xFmt: (v) => v, refs: [], zeroY: false }, o);
    this.s = []; this.hx = null; charts.push(this);
    hover(canvas, (mx, my, e) => { this.hx = mx; this.draw(); if (mx == null || !this.X) return hideTip();
      const xv = this.Xi(mx); let h = `<div class="tt">${(this.o.tipX || this.o.xFmt)(xv)}</div>`, any = false;
      for (const s of this.s) { const pt = this.near(s, xv); if (pt) { any = true; h += tipRow(s.color, s.label, pt.length > 2 ? this.o.yFmt(pt[1]) + " – " + this.o.yFmt(pt[2]) : this.o.yFmt(pt[1])); } }
      any ? showTip(h, e.clientX, e.clientY) : hideTip(); });
  }
  isConnected() { return this.c.isConnected && this.c.offsetParent !== null; }
  set(series) { this.s = series; this.draw(); return this; }
  near(s, xv) { let b = null, d = Infinity; for (const p of s.pts) { const dd = Math.abs(p[0] - xv); if (dd < d) { d = dd; b = p; } }
    return b && this.X && Math.abs(this.X(b[0]) - this.X(xv)) < (s.kind === "line" ? 12 : 8) ? b : null; }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c), o = this.o, p = o.p;
    const all = this.s.flatMap((s) => s.pts.flatMap((q) => (q.length > 2 ? [[q[0], q[1]], [q[0], q[2]]] : [q]))).filter((q) => q[1] != null && isFinite(q[1]));
    if (!all.length) { ctx.fillStyle = COL.t3; ctx.font = SFONT; ctx.textAlign = "center"; ctx.fillText(o.empty || "no data yet", w / 2, h / 2); return; }
    let xl = o.xlo ?? Math.min(...all.map((q) => q[0])), xh = o.xhi ?? Math.max(...all.map((q) => q[0]));
    let lo = Math.min(...all.map((q) => q[1])), hi = Math.max(...all.map((q) => q[1]));
    if (o.zeroY) lo = Math.min(lo, 0);
    if (hi - lo < 1e-12) { hi += 1; lo -= 1; } const pad = (hi - lo) * 0.08; hi += pad; if (!o.zeroY || lo < 0) lo -= pad;
    const X = (v) => p.l + ((v - xl) / (xh - xl || 1)) * (w - p.l - p.r); this.X = X; this.Xi = (px) => xl + ((px - p.l) / (w - p.l - p.r)) * (xh - xl);
    const Y = frame(ctx, w, h, p, lo, hi, o.yFmt);
    ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillStyle = COL.t3;
    for (const t of ticks(xl, xh, Math.max(2, Math.floor((w - p.l) / 110)))) ctx.fillText(o.xFmt(t), X(t), h - p.b + 7);
    ctx.save(); ctx.beginPath(); ctx.rect(p.l, p.t, w - p.l - p.r, h - p.t - p.b); ctx.clip();
    for (const r of o.refs) { if (r.x < xl || r.x > xh) continue; ctx.strokeStyle = r.color || COL.t3; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(X(r.x), p.t); ctx.lineTo(X(r.x), h - p.b); ctx.stroke(); ctx.setLineDash([]);
      if (r.label) { ctx.fillStyle = COL.t2; ctx.textAlign = "left"; ctx.textBaseline = "top"; ctx.fillText(r.label, X(r.x) + 4, p.t + 2); } }
    for (const s of this.s) {
      const pts = s.pts.filter((q) => q[1] != null && isFinite(q[1]));
      if (s.kind === "area" || s.kind === "line") {
        ctx.beginPath(); pts.forEach((q, i) => (i ? ctx.lineTo(X(q[0]), Y(q[1])) : ctx.moveTo(X(q[0]), Y(q[1]))));
        if (s.kind === "area" && pts.length) { ctx.lineTo(X(pts[pts.length - 1][0]), Y(Math.max(lo, 0))); ctx.lineTo(X(pts[0][0]), Y(Math.max(lo, 0))); ctx.closePath();
          ctx.fillStyle = rgba(s.color, 0.16); ctx.fill(); ctx.beginPath(); pts.forEach((q, i) => (i ? ctx.lineTo(X(q[0]), Y(q[1])) : ctx.moveTo(X(q[0]), Y(q[1])))); }
        ctx.strokeStyle = s.color; ctx.lineWidth = 2; ctx.setLineDash(s.dash ? [5, 4] : []); ctx.lineJoin = "round"; ctx.stroke(); ctx.setLineDash([]);
      } else if (s.kind === "range") {             // vertical bid-ask whiskers: pts = [x, lo, hi]
        ctx.strokeStyle = rgba(s.color, 0.7); ctx.lineWidth = 1.5;
        for (const q of s.pts) if (q[1] != null && q[2] != null) { ctx.beginPath(); ctx.moveTo(X(q[0]), Y(q[1])); ctx.lineTo(X(q[0]), Y(q[2])); ctx.stroke(); }
      } else for (const q of pts) dotAt(ctx, X(q[0]), Y(q[1]), s.r || 3, s.color);
    }
    if (this.hx != null && this.hx >= p.l && this.hx <= w - p.r) { ctx.strokeStyle = COL.t3; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(this.hx, p.t); ctx.lineTo(this.hx, h - p.b); ctx.stroke(); ctx.setLineDash([]); }
    ctx.restore();
  }
}
