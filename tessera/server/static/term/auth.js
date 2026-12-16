/* Tessera sign-in gate, user menu and role-aware UI. Loaded before the terminal scripts. */
"use strict";
(function () {
  // Every state-changing call carries X-Tessera: the server rejects writes without it (CSRF defence).
  const _fetch = window.fetch.bind(window);
  window.fetch = (url, opt = {}) => {
    const m = (opt.method || "GET").toUpperCase();
    if (m !== "GET" && m !== "HEAD" && (typeof url === "string" && url.startsWith("/"))) {
      opt = { ...opt, headers: { ...(opt.headers || {}), "X-Tessera": "1" }, credentials: "same-origin" };
    }
    return _fetch(url, opt);
  };
})();

const AUTH = { me: null, ready: null };
const MARK = `<svg width="44" height="44" viewBox="0 0 32 32" aria-hidden="true"><g transform="rotate(45 16 16)"><rect x="6" y="6" width="9" height="9" fill="#b8975e"/><rect x="17.5" y="6.5" width="8" height="8" fill="none" stroke="#b8975e"/><rect x="6.5" y="17.5" width="8" height="8" fill="none" stroke="#b8975e"/><rect x="17.5" y="17.5" width="8" height="8" fill="none" stroke="#b8975e"/></g></svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
async function authPost(path, body) {
  const r = await fetch("/api/auth/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.detail || r.status); return d;
}

function gate(view) {
  let g = document.getElementById("gate");
  if (!g) { g = document.createElement("div"); g.id = "gate"; document.body.appendChild(g); }
  const forms = {
    login: `<h1>Sign in</h1><label>Username<input id="gU" autocomplete="username" autofocus></label><label>Password<input id="gP" type="password" autocomplete="current-password"></label>
      <button class="btn" id="gGo">Sign in</button><p class="alt">Have an invite code? <a href="#" data-v="signup">Create your account</a></p>`,
    signup: `<h1>Create account</h1><label>Invite code<input id="gC" placeholder="XXXXXX-XXXXXX-XXXXXX" autocomplete="off"></label><label>Username<input id="gU" autocomplete="username"></label>
      <label>Password <span class="dim">(10+ characters)</span><input id="gP" type="password" autocomplete="new-password"></label>
      <button class="btn" id="gGo">Create account</button><p class="alt"><a href="#" data-v="login">Back to sign in</a></p>`,
    setup: `<h1>Set up Tessera</h1><p class="alt" style="margin-top:-6px">Create the first administrator. After this, everyone signs in, including you.</p><label>Username<input id="gU" autocomplete="username"></label>
      <label>Password <span class="dim">(10+ characters)</span><input id="gP" type="password" autocomplete="new-password"></label><button class="btn" id="gGo">Create administrator</button>
      <p class="alt"><a href="#" id="gCancel">Not now</a></p>`,
  };
  g.innerHTML = `<div class="gcard">${MARK}<div class="gwm">TESSERA</div>${forms[view]}<div class="gerr" id="gErr"></div>
    <p class="gfoot">Research and paper trading on live market data. Not investment advice.</p></div>`;
  g.querySelectorAll("[data-v]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); gate(a.dataset.v); }));
  if (document.getElementById("gCancel")) document.getElementById("gCancel").onclick = (e) => { e.preventDefault(); g.remove(); };
  const go = async () => {
    const v = (id) => document.getElementById(id)?.value || "";
    try {
      if (view === "login") await authPost("login", { username: v("gU"), password: v("gP") });
      if (view === "signup") await authPost("signup", { code: v("gC"), username: v("gU"), password: v("gP") });
      if (view === "setup") await authPost("setup", { username: v("gU"), password: v("gP") });
      location.reload();
    } catch (e) { document.getElementById("gErr").textContent = e.message; }
  };
  document.getElementById("gGo").onclick = go;
  g.querySelectorAll("input").forEach((i) => (i.onkeydown = (e) => { if (e.key === "Enter") go(); }));
}

function userMenu() {
  const me = AUTH.me, u = me.user, host = document.getElementById("userMenu"); if (!host) return;
  const label = u ? (u.local ? "Local admin" : esc(u.username)) : "Guest";
  host.innerHTML = `<button class="tbtn" id="umBtn">${label} <span class="dim">${u && !u.local ? u.role : u ? "" : "read-only"}</span></button>
    <div class="dd" id="umDd" style="left:auto;right:0;min-width:220px">
      ${u && u.local ? `<div class="note" style="padding:4px 8px 8px">Local mode: anyone on this computer has full control. Create an account to require sign-in.</div><label id="umSetup">Set up accounts…</label>` : ""}
      ${u && u.role === "admin" ? `<label id="umUsers">Users &amp; invites…</label><label id="umAudit">Audit log…</label>` : ""}
      ${u && !u.local ? `<label id="umPw">Change password…</label><label id="umOut">Sign out</label>` : ""}
      ${!u ? `<label id="umIn">Sign in…</label>` : ""}
      <label id="umHist">Trade history (CSV)</label>
    </div>`;
  const menu = host;
  document.getElementById("umBtn").onclick = (e) => { e.stopPropagation(); menu.classList.toggle("open"); };
  document.addEventListener("click", () => menu.classList.remove("open"));
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = () => { menu.classList.remove("open"); fn(); }; };
  on("umSetup", () => gate("setup"));
  on("umIn", () => gate("login"));
  on("umOut", async () => { await authPost("logout"); location.reload(); });
  on("umPw", passwordDialog);
  on("umUsers", usersDialog);
  on("umAudit", auditDialog);
  on("umHist", () => (location.href = "/api/x/history?fmt=csv"));
}

function passwordDialog() {
  dialog(`<h2>Change password</h2><div class="row"><label>Current password<input id="pwC" type="password" autocomplete="current-password"></label><label>New password (10+)<input id="pwN" type="password" autocomplete="new-password"></label></div>
    <div class="note" id="pwMsg">Other devices are signed out when the password changes.</div><div class="foot"><button class="btn ghost" onclick="closeDialog()">Cancel</button><button class="btn" id="pwGo">Change</button></div>`);
  document.getElementById("pwGo").onclick = async () => { try { await authPost("password", { current: document.getElementById("pwC").value, new: document.getElementById("pwN").value }); document.getElementById("pwMsg").textContent = "Changed."; } catch (e) { document.getElementById("pwMsg").textContent = e.message; } };
}

async function usersDialog() {
  let d; try { d = await (await fetch("/api/auth/users")).json(); } catch (e) { return; }
  const dt = (t) => (t ? new Date(t).toISOString().slice(0, 16).replace("T", " ") : "—");
  dialog(`<h2>Users &amp; invites</h2>
    <table class="data"><tr><th class="l">User</th><th class="l">Role</th><th class="l">Last sign-in (UTC)</th><th class="l">Status</th><th></th></tr>
    ${d.users.map((u) => `<tr><td class="l">${esc(u.username)}</td><td class="l"><select data-role="${u.id}">${["admin", "member"].map((r) => `<option ${r === u.role ? "selected" : ""}>${r}</option>`).join("")}</select></td>
      <td class="l">${dt(u.last_login)}</td><td class="l">${u.disabled ? '<span class="down">disabled</span>' : "active"}</td>
      <td><button class="btn ghost" data-dis="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? "Enable" : "Disable"}</button></td></tr>`).join("")}</table>
    <h2 style="font-size:17px;margin-top:20px">Invite someone</h2>
    <div class="form"><label>Role<select id="ivR"><option>member</option><option>admin</option></select></label><label>Valid for (days)<input id="ivD" value="7" style="width:70px"></label><button class="btn" id="ivGo">Create invite code</button></div>
    <div class="note" id="ivOut">Members can use every research screen and run the lab; only admins can trade, change settings or manage keys.</div>
    ${d.invites.length ? `<table class="data" style="margin-top:10px"><tr><th class="l">Code</th><th class="l">Role</th><th class="l">Expires</th><th class="l">Used by</th></tr>${d.invites.map((i) => `<tr><td class="l mono">${esc(i.hint)}</td><td class="l">${i.role}</td><td class="l">${dt(i.expires)}</td><td class="l">${i.used_by ? esc(i.used_by) : "—"}</td></tr>`).join("")}</table>` : ""}
    <div class="note" id="usMsg"></div><div class="foot"><button class="btn ghost" onclick="closeDialog()">Close</button></div>`);
  const upd = async (id, body) => { try { await authPost("users/" + id, body); usersDialog(); } catch (e) { document.getElementById("usMsg").textContent = e.message; } };
  document.querySelectorAll("[data-role]").forEach((s) => (s.onchange = () => upd(s.dataset.role, { role: s.value })));
  document.querySelectorAll("[data-dis]").forEach((b) => (b.onclick = () => upd(b.dataset.dis, { disabled: b.dataset.v === "1" })));
  document.getElementById("ivGo").onclick = async () => {
    const out = document.getElementById("ivOut");
    try { const r = await authPost("invites", { role: document.getElementById("ivR").value, days: +document.getElementById("ivD").value || 7 });
      out.innerHTML = `Invite code: <b class="mono" style="color:var(--brass-2);user-select:all">${r.code}</b>. ${r.note}`; } catch (e) { out.textContent = e.message; } };
}

async function auditDialog() {
  let d; try { d = await (await fetch("/api/x/audit?limit=300")).json(); } catch (e) { return; }
  dialog(`<h2>Audit log</h2><p class="note">Every state-changing request: who, from where, what, and the result. Secrets are never recorded.</p>
    <div style="max-height:60vh;overflow:auto"><table class="data"><tr><th class="l">Time (UTC)</th><th class="l">User</th><th class="l">IP</th><th class="l">Request</th><th>Status</th><th class="l">Detail</th></tr>
    ${d.rows.map((r) => `<tr><td class="l mono">${new Date(r.t).toISOString().slice(5, 19).replace("T", " ")}</td><td class="l">${esc(r.user || "—")}</td><td class="l mono">${esc(r.ip || "proxy")}</td><td class="l mono">${r.method} ${esc(r.path)}</td>
      <td class="${r.status >= 400 ? "down" : ""}">${r.status}</td><td class="l mono dim">${esc(JSON.stringify(r.detail)).slice(0, 80)}</td></tr>`).join("")}</table></div>
    <div class="foot"><button class="btn ghost" onclick="closeDialog()">Close</button></div>`);
}

AUTH.ready = (async () => {
  try { AUTH.me = await (await fetch("/api/auth/me")).json(); } catch (_) { AUTH.me = { user: null }; }
  window.DATA_VENUE = AUTH.me.data_venue || "Bybit";
  const u = AUTH.me.user, role = u ? u.role : AUTH.me.public ? "viewer" : null;
  document.documentElement.dataset.role = role || "none";
  if (!role) {
    const show = () => { gate("login"); if (AUTH.me.setup) document.getElementById("gErr").textContent =
      "This server has no accounts yet. On the server, run: python -m tessera user add <name> --role admin"; };
    document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", show) : show();
  }
  const ready = () => userMenu();
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", ready) : ready();
  return AUTH.me;
})();
