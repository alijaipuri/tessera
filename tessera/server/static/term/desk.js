/* Tessera desk additions: alerts inbox + push settings, verifiable forecast ledger, portfolio risk,
   and the "Methodology" toggle that keeps explanations one click away instead of on every screen. */
"use strict";

// ------------------------------------------------------------------ methodology toggle
(function methodology() {
  const open = new Set(JSON.parse(localStorage.tsMethod || '["learn"]'));
  const apply = (sec) => {
    const bar = sec.querySelector(":scope > .bar"), lead = sec.querySelector(":scope > .lead");
    if (!bar || !lead || bar.querySelector(".mbtn")) return;
    const id = sec.id.replace("scr-", ""), b = document.createElement("button");
    b.className = "mbtn"; b.textContent = open.has(id) ? "Hide methodology" : "Methodology";
    b.onclick = () => { open.has(id) ? open.delete(id) : open.add(id); localStorage.tsMethod = JSON.stringify([...open]);
      sec.classList.toggle("method", open.has(id)); b.textContent = open.has(id) ? "Hide methodology" : "Methodology"; };
    bar.appendChild(b); sec.classList.toggle("method", open.has(id));
  };
  const mo = new MutationObserver((ms) => { for (const m of ms) { const sec = m.target.closest ? m.target.closest(".screen.rep") : null; if (sec) apply(sec); } });
  document.querySelectorAll(".screen.rep").forEach((s) => mo.observe(s, { childList: true }));
})();

// ------------------------------------------------------------------ alerts
const AL = { last: 0, items: [], seen: +(localStorage.tsSeen || 0), cfg: null, push: [] };
const LV = { trade: "Trade", good: "Good", warn: "Warning", error: "Error", info: "Info" };
async function pollAlerts() {
  try {
    const d = await apx("alerts?since=" + AL.last);
    if (d.items.length) { AL.items = d.items.concat(AL.items).slice(0, 300); AL.last = d.last_id; }
    AL.cfg = d.config; AL.push = d.push_log;
    const unread = AL.items.filter((a) => a.id > AL.seen).length, b = $("bellN");
    b.textContent = unread > 99 ? "99+" : unread; b.hidden = !unread;
    if ($("drawer").classList.contains("on")) renderDrawer();
  } catch (_) { /* server restarting */ }
}
function renderDrawer() {
  const c = AL.cfg || {}, dest = [c.telegram?.configured && "Telegram", c.webhook?.configured && (c.webhook.host || "webhook")].filter(Boolean);
  $("drawerBody").innerHTML = (AL.items.length ? AL.items.map((a) => `<div class="al ${a.level}"><div class="t">${utc(a.t, true)} UTC · ${LV[a.level] || a.level}</div>${a.text}</div>`).join("")
    : `<div class="empty">No alerts yet. Trades, validation changes, drift alarms, model promotions and engine errors appear here.</div>`);
  $("drawerPush").innerHTML = dest.length ? `Pushing ${c.levels.join(", ")} to ${dest.join(" and ")}` : "Push notifications off";
}
function toggleDrawer(on) {
  const d = $("drawer"); on = on ?? !d.classList.contains("on"); d.classList.toggle("on", on);
  if (on) { AL.seen = AL.last; localStorage.tsSeen = AL.seen; $("bellN").hidden = true; renderDrawer(); }
}
function alertsDialog() {
  const c = AL.cfg || { telegram: {}, webhook: {}, levels: ["trade", "good", "warn", "error"] };
  dialog(`<h2>Alert delivery</h2>
    <p class="note">Alerts always appear in the inbox. To get them on your phone, add a Telegram bot (create one with @BotFather, then send it a message and use your chat id) or a Discord / Slack incoming-webhook URL.
    Tokens are stored in <code>data/.env</code> (owner-only) and never shown again; only Telegram and Discord/Slack hosts are accepted.</p>
    <div class="row">
      <label>Telegram bot token ${c.telegram.configured ? `<span class="dim">set · …${c.telegram.token_last4}</span>` : ""}<input id="alTok" type="password" placeholder="${c.telegram.configured ? "leave blank to keep" : "123456:ABC…"}"></label>
      <label>Telegram chat id<input id="alChat" value="${c.telegram.chat || ""}" placeholder="e.g. 123456789"></label>
      <label style="grid-column:1/3">Discord or Slack webhook URL ${c.webhook.configured ? `<span class="dim">set · ${c.webhook.host}</span>` : ""}<input id="alHook" type="password" placeholder="${c.webhook.configured ? "leave blank to keep" : "https://discord.com/api/webhooks/…"}"></label>
    </div>
    <div class="form">${Object.entries(LV).map(([k, v]) => `<label style="flex-direction:row;align-items:center;gap:6px;font-size:12px;color:var(--text-2)"><input type="checkbox" data-lv="${k}" ${c.levels.includes(k) ? "checked" : ""}> ${v}</label>`).join("")}</div>
    <div class="note" id="alMsg">${(AL.push || []).slice(0, 3).map((p) => `${utc(p.t, true)} · ${p.kind || "push"} · ${p.ok ? "delivered" : "failed: " + (p.why || p.status)}`).join("<br>")}</div>
    <div class="foot"><button class="btn ghost" id="alClear">Remove destinations</button><button class="btn ghost" id="alTest">Send test</button><button class="btn" id="alSave">Save</button></div>`);
  const body = () => { const b = { levels: [...document.querySelectorAll("[data-lv]")].filter((x) => x.checked).map((x) => x.dataset.lv), tg_chat: $("alChat").value };
    if ($("alTok").value) b.tg_token = $("alTok").value; if ($("alHook").value) b.webhook = $("alHook").value; return b; };
  const post = (p, b) => apx(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
  $("alSave").onclick = async () => { try { AL.cfg = await post("alerts/config", body()); $("alMsg").textContent = "Saved."; } catch (e) { $("alMsg").textContent = e.message; } };
  $("alClear").onclick = async () => { AL.cfg = await post("alerts/config", { tg_token: "", tg_chat: "", webhook: "" }); closeDialog(); };
  $("alTest").onclick = async () => { $("alMsg").textContent = "Sending…"; try { await post("alerts/config", body()); const r = await post("alerts/test", {});
    $("alMsg").textContent = r.results.map((x) => `${x.kind || "push"}: ${x.ok ? "delivered" : "failed (" + (x.why || x.status) + ")"}`).join(" · "); } catch (e) { $("alMsg").textContent = e.message; } };
}

// ------------------------------------------------------------------ verifiable ledger (Validation screen)
async function ledgerCards(host) {
  let d; try { d = await apx("ledger"); } catch (e) { host.innerHTML = ""; return; }
  const span = d.first_t ? `${utc(d.first_t, true)} → ${utc(d.last_t, true)} UTC` : "starts with the first live bar";
  host.innerHTML = `<div class="card c12"><h3>Forecast ledger <span class="legend">every live forecast, hash-chained when issued</span></h3>
    <div class="kgrid">
      <div><div class="k">Blocks</div><div class="v">${d.blocks.toLocaleString()}</div><div class="s">one per live 5m bar · all models × symbols</div></div>
      <div><div class="k">Covers</div><div class="v" style="font-size:13px">${span}</div><div class="s">${(d.bytes / 1024).toFixed(0)} KB on disk</div></div>
      <div><div class="k">Integrity</div><div class="v" id="lgV">not checked</div><div class="s"><a href="#" id="lgVer">Verify the whole chain</a> · <a href="/api/x/ledger/download">Download</a></div></div>
    </div>
    <div class="note" style="margin-top:12px">Head hash <span class="chain" style="color:var(--text)">${d.head}</span> <a href="#" id="lgCopy">copy</a></div>
    <div class="note">Each block holds the calibrated probabilities every model issued at a bar close, the time it was issued, and the hash of the block before it. Changing any past forecast breaks every later hash.
      Publish the head hash somewhere you don't control (a git commit, a post) and anyone can later check that no forecast since was rewritten. Backfill forecasts aren't included: only ones issued live, an hour before their outcome.</div>
    ${d.recent.length ? `<div style="overflow:auto;margin-top:10px"><table class="data"><tr><th class="l">Block</th><th class="l">Bar (UTC)</th><th>Issued after close</th><th>Symbols</th><th class="l">EVO champion</th><th class="l">Hash</th></tr>
      ${d.recent.map((b) => `<tr><td class="l">${b.i}</td><td class="l mono">${utc(b.t, true)}</td><td>${b.lead_s}s</td><td>${b.symbols}</td><td class="l">${b.evo || "—"}</td><td class="l mono dim">${b.h.slice(0, 16)}…</td></tr>`).join("")}</table></div>` : ""}
  </div>`;
  $("lgVer").onclick = async (e) => { e.preventDefault(); $("lgV").textContent = "checking…"; const v = await apx("ledger/verify", { method: "POST" });
    $("lgV").innerHTML = v.ok ? `<span class="up">Intact</span> <span class="dim" style="font-size:11px">${v.blocks.toLocaleString()} blocks</span>` : `<span class="down">Broken at block ${v.bad_block}</span> <span class="dim" style="font-size:11px">${v.why}</span>`; };
  $("lgCopy").onclick = (e) => { e.preventDefault(); navigator.clipboard?.writeText(d.head); e.target.textContent = "copied"; };
}

// ------------------------------------------------------------------ portfolio risk (Trades screen)
function corrColor(c) { // diverging: orange (negative) ← slate (0) → blue (positive); the number is always printed
  const t = Math.max(-1, Math.min(1, c)), g = [27, 35, 52], e = t >= 0 ? [52, 98, 168] : [150, 88, 52], a = Math.abs(t);
  return `rgb(${g.map((x, i) => Math.round(x + (e[i] - x) * a)).join(",")})`;
}
async function riskCards(host) {
  let d; try { d = await apx("risk"); } catch (e) { host.innerHTML = ""; return; }
  const n = d.symbols.length, sy = d.symbols.map(short);
  host.innerHTML = `
    <div class="card c12"><h3>Portfolio risk <span class="legend">open book · ${d.days}-day hourly returns (${d.n_hours} hours)</span></h3>
      <div class="kgrid">
        <div><div class="k">Gross / net exposure</div><div class="v">${usd(d.gross, 0)} / ${usd(d.net, 0)}</div><div class="s">${d.positions.length} open position${d.positions.length === 1 ? "" : "s"} · equity ${usd(d.equity, 0)}</div></div>
        <div><div class="k">Net beta to BTC</div><div class="v">${usd(d.beta_net, 0)}</div><div class="s">BTC-equivalent exposure</div></div>
        <div><div class="k">VaR 95% · 1 hour / 1 day</div><div class="v">${usd(d.var95_1h, 0)} / ${usd(d.var95_1d, 0)}</div><div class="s">parametric, from the covariance below</div></div>
        <div><div class="k">Worst hour, historical</div><div class="v">${usd(d.hist_worst_1h, 0)}</div><div class="s">today's book replayed over ${d.days} days</div></div>
        <div><div class="k">Average pairwise correlation</div><div class="v">${d.avg_corr.toFixed(2)}</div><div class="s">${d.avg_corr > 0.5 ? "12 symbols ≈ far fewer independent bets" : "reasonably diversified"}</div></div>
      </div>
    </div>
    <div class="card c8"><h3>Correlation of hourly returns <span class="legend"><span><i style="background:${corrColor(-0.8)}"></i>negative</span><span><i style="background:${corrColor(0)}"></i>none</span><span><i style="background:${corrColor(0.8)}"></i>positive</span></span></h3>
      <div style="overflow:auto"><table class="data heat"><tr><th></th>${sy.map((s) => `<th style="text-align:center">${s}</th>`).join("")}</tr>
      ${d.corr.map((row, i) => `<tr><td class="l">${sy[i]}</td>${row.map((c, j) => `<td class="hc" style="background:${i === j ? "transparent" : corrColor(c)}" title="${sy[i]} / ${sy[j]}: ${c.toFixed(2)}">${i === j ? "" : c.toFixed(2)}</td>`).join("")}</tr>`).join("")}</table></div></div>
    <div class="card c4"><h3>Per symbol</h3><table class="data"><tr><th class="l">Symbol</th><th>Vol (ann.)</th><th>Beta to BTC</th><th>Exposure</th></tr>
      ${d.symbols.map((s, i) => { const p = d.positions.filter((x) => x.symbol === s).reduce((a, x) => a + x.notional, 0);
        return `<tr><td class="l">${sy[i]}</td><td>${pct(d.vol_ann[i], 0)}</td><td>${d.beta_btc[i].toFixed(2)}</td><td class="${p > 0 ? "up" : p < 0 ? "down" : "dim"}">${p ? (p > 0 ? "+" : "−") + usd(Math.abs(p), 0) : "—"}</td></tr>`; }).join("")}</table></div>`;
}

// ------------------------------------------------------------------ wiring
(function wire() {
  $("bell").onclick = () => toggleDrawer();
  $("drawerClose").onclick = () => toggleDrawer(false);
  $("drawerCfg").onclick = () => alertsDialog();
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleDrawer(false); });
  pollAlerts(); setInterval(pollAlerts, 5000);
  // cards join the screen's own grid (display: contents); `before` picks the card they go in front of
  const hook = (id, fn, before) => new MutationObserver(() => { const sec = $(id), grid = sec.querySelector(":scope > .grid");
    if (grid && !sec.querySelector(".desk-x")) { const g = document.createElement("div"); g.className = "desk-x"; g.style.display = "contents";
      const ref = before ? before(grid) : null; ref ? grid.insertBefore(g, ref) : grid.appendChild(g); fn(g); } }).observe($(id), { childList: true });
  hook("scr-valid", ledgerCards);
  hook("scr-trades", riskCards, (grid) => [...grid.children].find((c) => /Trade log/.test(c.querySelector("h3")?.textContent || "")));
})();
