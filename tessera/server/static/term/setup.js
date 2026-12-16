/* First-run setup screen: shown while there is no trained harness yet (a new install, or the desktop app's
   first launch). Polls /api/t/setup and reloads the terminal when the models are ready. */
"use strict";
(async function firstRun() {
  await AUTH.ready;
  if (!document.documentElement.dataset.role) return;            // the sign-in gate is showing
  let st;
  try { st = await (await fetch("/api/t/setup")).json(); } catch (_) { return; }
  if (!st.needed) return;
  const admin = document.documentElement.dataset.role === "admin";
  const el = document.createElement("div"); el.id = "firstrun"; document.body.appendChild(el);
  const steps = [["download", "Download market history"], ["train", "Train and score the models"], ["start", "Start the live engine"]];
  const order = { "": -1, download: 0, train: 1, start: 2, done: 3 };
  const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  function draw(s) {
    const k = order[s.phase] ?? -1, idle = !s.running && !s.done && !s.error;
    el.innerHTML = `<div class="fcard">${MARK}<div class="gwm">TESSERA</div>
      <h1>${s.error ? "Setup couldn't finish" : idle ? "Welcome to Tessera" : "Preparing Tessera for first use"}</h1>
      <p class="lead">${idle ? `Before it can forecast, Tessera downloads the last ${s.days} days of 5-minute bars for ${s.symbols} markets from ${window.DATA_VENUE || "Bybit"}'s public API, then trains and scores its four models walk-forward, exactly as it will run live. This happens once and takes about 5–10 minutes.`
        : s.error ? "" : `Downloading ${s.days} days of history for ${s.symbols} markets and training the four models walk-forward. This happens once.`}</p>
      ${idle ? "" : `<div class="fsteps">${steps.map(([id, l], i) => `<div class="${i < k ? "ok" : i === k && !s.error ? "on" : ""}"><i></i>${l}</div>`).join("")}</div>
      <div class="fbar"><b style="width:${(s.pct * 100).toFixed(1)}%"></b></div>
      <div class="fmeta"><span>${s.error ? "" : s.detail}</span><span>${s.error ? "" : `${Math.round(s.pct * 100)}% · ${mmss(s.elapsed)}`}</span></div>`}
      ${s.error ? `<div class="gerr">${s.error}</div>` : ""}
      ${(idle || s.error) ? (admin ? `<button class="btn" id="frGo">${s.error ? "Try again" : "Start setup"}</button>`
        : `<p class="alt">An administrator needs to run setup on the server.</p>`) : ""}
      <p class="gfoot">Paper trading by default · orders only ever go to Bybit's demo or testnet servers · not investment advice</p></div>`;
    const b = document.getElementById("frGo");
    if (b) b.onclick = async () => { b.disabled = true; try { draw(await (await fetch("/api/t/setup", { method: "POST" })).json()); } catch (_) { b.disabled = false; } poll(); };
  }
  let timer = null;
  async function poll() {
    clearTimeout(timer);
    try { st = await (await fetch("/api/t/setup")).json(); } catch (_) { timer = setTimeout(poll, 2000); return; }
    if (!st.needed) { st.phase = "done"; st.pct = 1; draw(st); setTimeout(() => location.reload(), 700); return; }
    draw(st);
    if (st.running) timer = setTimeout(poll, 1000);
  }
  draw(st); if (st.running) poll();
})();
