/* Tessera terminal: OPTIONS & VOLATILITY desk (F12). Live surface from /api/x/options. */
"use strict";
const OP = { coin: "BTC", exp: 0, level: 0 };
const vp = (v, d = 1) => (v == null || !isFinite(v) ? "—" : (v * 100).toFixed(d));             // vol points
const vps = (v, d = 1) => (v == null || !isFinite(v) ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v * 100).toFixed(d));
const usd0 = (v) => (v == null || !isFinite(v) ? "—" : "$" + Math.round(v).toLocaleString());
const okMark = (ok, yes = "clean", no = "violated") => (ok == null ? `<span class="dim">—</span>` : ok ? `<span class="up">✓ ${yes}</span>` : `<span class="down">✗ ${no}</span>`);

SCREENS.options = async function () {
  const el = $("scr-options");
  if (!el.innerHTML) el.innerHTML = `<div class="loading">Pulling the full option chain and fitting a smile to every expiry…</div>`;
  let d;
  try { d = await apx(`options?coin=${OP.coin}&exp=${OP.exp}&level=${OP.level}`); }
  catch (err) { el.innerHTML = `<div class="bar"><h1>Options &amp; volatility</h1>${coinSeg2()}</div><div class="banner">${err.message}</div>`; wireSeg("opC", (c) => { OP.coin = c; OP.exp = 0; OP.level = 0; SCREENS.options(); }); return; }
  OP.exp = d.exp; OP.level = d.level;
  const sm = d.smile, fitted = d.slices.filter((s) => s.svi);
  const par = d.slices.reduce((a, s) => ({ checked: a.checked + s.parity.checked, cross: a.cross + s.parity.crossings }), { checked: 0, cross: 0 });
  const stat = d.slices.reduce((a, s) => ({ checked: a.checked + s.static.checked, bad: a.bad + s.static.call_spreads + s.static.butterflies }), { checked: 0, bad: 0 });
  const bflyBad = fitted.filter((s) => s.butterfly_ok === false).length, calBad = fitted.filter((s) => s.calendar_ok === false).length;
  const move = sm.implied_move != null ? sm.implied_move * sm.F : null;
  el.innerHTML = `<div class="bar"><h1>Options &amp; volatility</h1>${coinSeg2()}
      <select id="opE" class="sel">${fitted.map((s) => `<option value="${s.exp}" ${s.exp === d.exp ? "selected" : ""}>${s.label} · ${s.days < 1 ? (s.days * 24).toFixed(0) + "h" : s.days.toFixed(0) + "d"}</option>`).join("")}</select>
      <span class="pill live"><span class="dot"></span>${d.venue} · ${d.n_quotes.toLocaleString()} options · ${utc(d.t, true)} UTC</span></div>
    <p class="lead">A vol desk's view, rebuilt from the raw quotes every 20 seconds. Each option's bid and ask are turned into implied vols with <b>Black-76 on the forward</b>; a <b>raw-SVI smile</b> is fitted per expiry to the bid/ask mids, weighted by how tight the quote is. From the fits come the desk grid (10Δ/25Δ puts, ATM, calls, risk reversals, butterflies), the term structure and forward vols, and the <b>market-implied distribution</b> of the price at expiry (Gatheral's density formula), so "what is the chance it ends above X" is read off the market, not guessed. Every expiry is checked for <b>static arbitrage</b>: Durrleman's condition on each smile, total variance across expiries, and on the live quotes put-call parity, call spreads and butterflies after taker fees.</p>
    <div class="grid">
      ${kpi("c3", "30-day ATM implied vs realized", `${vp(d.atm30)} <span class="dim">/</span> ${vp(d.realized?.rv_30d)}`, d.vrp30 != null ? `variance premium ${vps(d.vrp30)} vol pts · ${d.vrp30 >= 0 ? "options rich to history" : "options cheap to history"}` : "realized vol unavailable")}
      ${kpi("c3", `25Δ risk reversal · ${sm.label}`, vps(sm.rr25), sm.rr25 != null ? (sm.rr25 < 0 ? "puts bid over calls: market pays for crash cover" : "calls bid over puts: upside demand") + ` · fly ${vps(sm.bf25)}` : "")}
      ${kpi("c3", `Implied move to ${sm.label}`, move != null ? "±" + usd0(move) : "—", move != null ? `±${(sm.implied_move * 100).toFixed(1)}% one s.d. · forward ${usd0(sm.F)}` : "")}
      ${kpi("c3", "Static arbitrage", par.cross + stat.bad + bflyBad + calBad === 0 ? `<span class="up">none</span>` : `<span class="down">${par.cross + stat.bad + bflyBad + calBad} found</span>`, `${par.checked} parity · ${stat.checked} spread/fly quotes · ${fitted.length} smiles · ${Math.max(0, fitted.length - 1)} calendars`)}
      ${card("c8", `Volatility smile · ${sm.label} ${leg([[COL.brass, "SVI fit", "ln"], [COL.logit, "bid–ask"], [COL.text, "mid"]])}`, `<div class="ch" style="height:300px"><canvas id="opS"></canvas></div><div class="note">x = strike, y = implied vol. Fit error ${sm.rmse != null ? vp(sm.rmse, 2) + " vol pts RMS" : "—"} over ${sm.n_fit} out-of-the-money quotes. Dashed lines: forward and the 25Δ strikes.</div>`)}
      ${card("c4", `Market-implied distribution · ${sm.label}`, `<div class="ch" style="height:200px"><canvas id="opD"></canvas></div>
        <div class="form" style="margin-top:8px"><label>Price at expiry above<input id="opL" value="${Math.round(d.level)}" size="9"></label><button class="btn" id="opGo">Ask</button></div>
        <div class="big" style="margin:6px 0 4px">${d.p_above != null ? (d.p_above * 100).toFixed(1) + "%" : "—"} <span class="dim" style="font-size:12px">above ${usd0(d.level)} · ${(d.p_below * 100).toFixed(1)}% below</span></div>
        <table class="data"><tr>${["5%", "25%", "median", "75%", "95%"].map((x) => `<th>${x}</th>`).join("")}</tr><tr>${["p05", "p25", "p50", "p75", "p95"].map((k) => `<td>${usd0(sm.quantiles?.[k])}</td>`).join("")}</tr></table>
        <div class="note">Risk-neutral, not a forecast: it prices in what traders pay for protection. Density integrates to ${f2(sm.density_mass, 3)}.</div>`)}
      ${card("c6", `Term structure ${leg([[COL.brass, "ATM vol", "ln"], [COL.logit, "forward vol", "ln"]])}`, `<div class="ch" style="height:240px"><canvas id="opT"></canvas></div><div class="note">Forward vol is the vol the market implies <i>between</i> two expiries: √(Δ total variance / Δ time).</div>`)}
      ${card("c6", `Dealer gamma by strike · ${sm.label}`, `<div class="ch" style="height:240px"><canvas id="opG"></canvas></div><div class="note">$ of hedging flow per 1% move, from open interest × gamma. <b>Assumes</b> the usual convention that dealers are long calls and short puts; the real split is not public.</div>`)}
      ${card("c12", "The desk grid · implied vol by delta", `<div style="overflow:auto"><table class="data"><tr><th class="l">Expiry</th><th>Days</th><th>Forward</th><th>10Δ put</th><th>25Δ put</th><th>ATM</th><th>25Δ call</th><th>10Δ call</th><th>25Δ RR</th><th>25Δ fly</th><th>Fwd vol</th><th>Fit RMS</th><th>Smile arb</th><th>Calendar</th><th>Parity (crossings / checked)</th><th>Best parity edge</th></tr>
        ${d.slices.map((s) => `<tr class="${s.exp === d.exp ? "sel" : ""}"><td class="l">${s.label}</td><td>${s.days < 1 ? (s.days * 24).toFixed(0) + "h" : s.days.toFixed(1)}</td><td>${usd0(s.F)}</td>
          <td>${vp(s.p10)}</td><td>${vp(s.p25)}</td><td><b>${vp(s.atm)}</b></td><td>${vp(s.c25)}</td><td>${vp(s.c10)}</td>
          <td class="${s.rr25 < 0 ? "down" : "up"}">${vps(s.rr25)}</td><td>${vps(s.bf25)}</td><td>${vp(s.fwd_vol)}</td><td>${s.rmse != null ? vp(s.rmse, 2) : `<span class="dim">${s.n_fit} quotes</span>`}</td>
          <td>${okMark(s.butterfly_ok)}</td><td>${okMark(s.calendar_ok)}</td><td>${s.parity.crossings} / ${s.parity.checked}</td><td class="${(s.parity.best_edge_usd || -1) > 0 ? "up" : "dim"}">${s.parity.best_edge_usd != null ? usd0(s.parity.best_edge_usd) : "—"}</td></tr>`).join("")}</table></div>
        <div class="note">Vols in points. Negative best edge = the cost of the cheapest parity trade after fees, i.e. no free money. 25Δ RR = call vol − put vol; fly = wings minus ATM.</div>`)}
      ${card("c12", `Chain · ${sm.label} · forward ${usd0(sm.F)}`, `<div style="max-height:440px;overflow:auto"><table class="data chain"><tr><th>OI</th><th>Δ</th><th>IV</th><th>Bid</th><th>Ask</th><th class="k">Strike</th><th>Bid</th><th>Ask</th><th>IV</th><th>Δ</th><th>OI</th></tr>
        ${d.chain.map((r) => { const c = r.c || {}, p = r.p || {}, itmC = r.K < sm.F, atm = Math.abs(Math.log(r.K / sm.F)) < 0.01;
          return `<tr class="${atm ? "sel" : ""}"><td class="${itmC ? "itm" : ""}">${c.oi ? fmtBig(c.oi) : ""}</td><td class="${itmC ? "itm" : ""}">${f2(c.delta)}</td><td class="${itmC ? "itm" : ""}">${vp(c.iv)}</td><td class="${itmC ? "itm" : ""}">${usd0(c.bid)}</td><td class="${itmC ? "itm" : ""}">${usd0(c.ask)}</td>
          <td class="k">${r.K.toLocaleString()}</td><td class="${!itmC ? "itm" : ""}">${usd0(p.bid)}</td><td class="${!itmC ? "itm" : ""}">${usd0(p.ask)}</td><td class="${!itmC ? "itm" : ""}">${vp(p.iv)}</td><td class="${!itmC ? "itm" : ""}">${f2(p.delta)}</td><td class="${!itmC ? "itm" : ""}">${p.oi ? fmtBig(p.oi) : ""}</td></tr>`; }).join("")}</table></div>
        <div class="note">Calls left, puts right; shaded = in the money. Prices in USD, IV and Δ from the venue mark (Black-76 Greeks).</div>`)}
    </div>`;
  wireSeg("opC", (c) => { OP.coin = c; OP.exp = 0; OP.level = 0; SCREENS.options(); });
  $("opE").onchange = (e) => { OP.exp = +e.target.value; OP.level = 0; SCREENS.options(); };
  const ask = () => { const v = parseFloat($("opL").value.replace(/[,$]/g, "")); if (v > 0) { OP.level = v; SCREENS.options(); } };
  $("opGo").onclick = ask; $("opL").onkeydown = (e) => e.key === "Enter" && ask();
  const kf = (v) => "$" + (v >= 10000 ? (v / 1000).toFixed(0) + "k" : Math.round(v).toLocaleString());
  const pts = sm.points || [];
  new XY($("opS"), { yFmt: (v) => (v * 100).toFixed(1), xFmt: kf, tipX: (v) => "strike " + usd0(v),
    refs: [{ x: sm.F, label: "fwd", color: COL.t2 }, { x: sm.K_p25, label: "25Δp" }, { x: sm.K_c25, label: "25Δc" }].filter((r) => r.x) })
    .set([{ label: "bid–ask", color: COL.logit, kind: "range", pts: pts.map((q) => [q.K, q.bid, q.ask]) },
          { label: "SVI", color: COL.brass, kind: "line", pts: (sm.curve || []).map((q) => [q.K, q.iv]) },
          { label: "mid", color: COL.text, kind: "dots", r: 2.5, pts: pts.map((q) => [q.K, q.mid]) }]);
  new XY($("opD"), { yFmt: (v) => (v * sm.F).toFixed(2) + "%", xFmt: kf, tipX: (v) => usd0(v), zeroY: true, p: { l: 52, r: 12, t: 10, b: 24 },
    refs: [{ x: sm.F, label: "fwd", color: COL.t2 }, { x: d.level, label: "X", color: COL.brass }] })
    .set([{ label: "density (per 1% of fwd)", color: COL.logit, kind: "area", pts: (sm.density || []).map((q) => [q.K, q.pdf]) }]);
  new XY($("opT"), { yFmt: (v) => (v * 100).toFixed(0), xFmt: (v) => v.toFixed(0) + "d", tipX: (v) => v.toFixed(1) + " days" })
    .set([{ label: "ATM vol", color: COL.brass, kind: "line", pts: fitted.map((s) => [s.days, s.atm]) },
          { label: "ATM", color: COL.brass, kind: "dots", pts: fitted.map((s) => [s.days, s.atm]) },
          { label: "forward vol", color: COL.logit, kind: "line", dash: true, pts: fitted.filter((s) => s.fwd_vol).map((s) => [s.days, s.fwd_vol]) }]);
  const g = (sm.gex || []).filter((q) => Math.abs(Math.log(q.K / sm.F)) < 0.35);
  new Bars($("opG"), { fmt: (v) => "$" + fmtBig(v), name: "gamma $/1%", labelEvery: Math.max(1, Math.ceil(g.length / 10)) })
    .set(g.map((q) => ({ label: kf(q.K), tip: "strike " + usd0(q.K), v: q.usd_per_1pct })));
  every("options", 20000, SCREENS.options);
};

function coinSeg2() { return `<div class="seg" id="opC">${["BTC", "ETH"].map((c) => `<button data-c="${c}" class="${c === OP.coin ? "on" : ""}">${c}</button>`).join("")}</div>`; }

// ================================================================ PRE-TRADE RISK GATEWAY (Execution screen)
const GW_FIELDS = [["max_order_notional", "Fat finger $"], ["price_collar_bps", "Price collar bp"], ["max_quote_age_s", "Max data age s"], ["max_gross_leverage", "Max gross ×"],
  ["max_orders_per_min", "Orders / min"], ["dup_window_s", "Duplicate window s"], ["daily_loss_pct", "Daily loss (fraction)"]];
const GT = { symbol: "BTCUSDT", side: 1, usd: 5000, offset_bps: 0 };
window.renderGateway = async function () {
  const box = $("gwBox"); if (!box) return;
  let g; try { g = await apx("gateway"); } catch (e) { box.innerHTML = `<div class="note">${e.message}</div>`; return; }
  const admin = AUTH?.me?.user?.role === "admin", L = g.limits, c = g.counts;
  const row = (r) => `<tr><td class="l">${r.ok ? '<span class="up">✓</span>' : '<span class="down">✗</span>'} ${r.check}</td><td class="l dim">${r.detail}</td></tr>`;
  box.innerHTML = `<div class="kgrid">
      <div><div class="k">Status</div><div class="v ${L.enabled ? "up" : "down"}">${L.enabled ? "enforcing" : "monitor only"}</div><div class="s">10 checks · independent of the strategy's own limits</div></div>
      <div><div class="k">Orders checked</div><div class="v">${c.checked}</div><div class="s">${c.accepted} accepted · ${c.rejected} rejected</div></div>
      <div><div class="k">Rejections by check</div><div class="v" style="font-size:14px">${Object.entries(c.by_check).map(([k, v]) => `${k} ${v}`).join(" · ") || "none"}</div><div class="s">since the engine started</div></div>
      <div><div class="k">Check latency</div><div class="v">${g.latency_us_p50 != null ? f2(g.latency_us_p50, 1) + "µs" : "—"}</div><div class="s">${g.latency_us_max != null ? "max " + f2(g.latency_us_max, 1) + "µs" : "p50 over recent orders"}</div></div></div>
    <div class="grid" style="margin-top:14px">
      <div class="c4"><h4 class="sub-h">Limits</h4><div class="form">${GW_FIELDS.map(([k, l]) => `<label>${l}<input data-gw="${k}" value="${L[k]}" size="8" ${admin ? "" : "disabled"}></label>`).join("")}
        <label>Enforce<select data-gw="enabled" ${admin ? "" : "disabled"}><option value="true" ${L.enabled ? "selected" : ""}>yes</option><option value="false" ${!L.enabled ? "selected" : ""}>monitor only</option></select></label>
        ${admin ? `<button class="btn" id="gwSave">Save limits</button>` : `<span class="dim">admins can change limits</span>`}</div>
        <div class="note">A daily-loss breach also engages the kill switch. Changes are written to the audit log.</div></div>
      <div class="c4"><h4 class="sub-h">Test an order (dry run, nothing is sent)</h4><div class="form">
        <label>Symbol<input id="gtS" value="${GT.symbol}" size="10"></label><label>Side<select id="gtD"><option value="1" ${GT.side > 0 ? "selected" : ""}>Buy</option><option value="-1" ${GT.side < 0 ? "selected" : ""}>Sell</option></select></label>
        <label>Notional $<input id="gtU" value="${GT.usd}" size="8"></label><label>Price vs mid bp<input id="gtO" value="${GT.offset_bps}" size="5"></label><button class="btn" id="gtGo">Check</button></div>
        <div id="gtOut" class="note">Try $50,000 for a fat-finger reject, or 200bp away from the mid for a price-collar reject.</div></div>
      <div class="c4"><h4 class="sub-h">Recent decisions</h4><div style="max-height:260px;overflow:auto"><table class="data">${g.recent.length ? g.recent.map((r) => `<tr><td class="l">${utc(r.t, true)}</td><td class="l">${r.side > 0 ? "BUY" : "SELL"} ${short(r.symbol)}</td><td>$${fmtBig(r.notional)}</td><td class="l">${r.ok ? '<span class="up">accepted</span>' : '<span class="down">' + r.failed.join(", ") + "</span>"}</td></tr>`).join("") : `<tr><td class="l dim">No live orders yet. The harness sends one when a model finds an edge.</td></tr>`}</table></div></div>
    </div>`;
  if (admin) $("gwSave").onclick = async () => {
    const body = {}; box.querySelectorAll("[data-gw]").forEach((i) => (body[i.dataset.gw] = i.dataset.gw === "enabled" ? i.value === "true" : parseFloat(i.value)));
    try { await post("gateway", body); renderGateway(); } catch (e) { alert(e.message); } };
  $("gtGo").onclick = async () => {
    Object.assign(GT, { symbol: $("gtS").value.toUpperCase().replace(/^([A-Z0-9]+?)(USDT)?$/, "$1USDT"), side: +$("gtD").value, usd: parseFloat($("gtU").value), offset_bps: parseFloat($("gtO").value) || 0 });
    try { const r = await post("gateway/test", GT);
      $("gtOut").innerHTML = `<b class="${r.ok ? "up" : "down"}">${r.ok ? "Would be accepted" : "Would be rejected: " + r.failed.join(", ")}</b> · checked in ${f2(r.latency_us, 1)}µs<table class="data" style="margin-top:6px">${r.checks.map(row).join("")}</table>`;
    } catch (e) { $("gtOut").innerHTML = `<span class="down">${e.message}</span>`; } };
};
