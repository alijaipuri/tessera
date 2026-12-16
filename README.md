<p align="center"><img src="docs/icon.svg" width="88" alt="Tessera"></p>

<h1 align="center">Tessera</h1>

<p align="center"><b>Forecasts you can audit.</b> An open-source research trading terminal on live market data.<br>
It forecasts, validates, executes and self-improves, and shows every number it relies on.</p>

<p align="center">
  <a href="https://alijaipuri.github.io/tessera/?v=6"><b>Website &amp; live demo</b></a> ·
  <a href="https://alijaipuri.github.io/tessera/?v=6#watch">Watch it run (2½ min video)</a> ·
  <a href="#download"><b>Download the app</b></a> ·
  <a href="https://alijaipuri.github.io/tessera/app/">Phone app</a> ·
  <a href="https://codespaces.new/alijaipuri/tessera?quickstart=1">Run it in your browser</a> ·
  <a href="#quickstart">Run it locally</a>
</p>

<p align="center">
  <a href="https://github.com/alijaipuri/tessera/actions/workflows/ci.yml"><img src="https://github.com/alijaipuri/tessera/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/alijaipuri/tessera/releases/latest"><img src="https://img.shields.io/github/v/release/alijaipuri/tessera?label=app&color=b8975e" alt="Latest app release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-b8975e" alt="MIT licence"></a>
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12-4f8be0" alt="Python 3.11 | 3.12">
</p>

<p align="center"><a href="https://alijaipuri.github.io/tessera/?v=6#watch"><img src="docs/img/video-preview.jpg" width="820" alt="Watch Tessera running: 2½ minute video walkthrough"></a><br><sub>Click to watch the full terminal running on live data, in chapters.</sub></p>

## Download

**Fastest, with no security prompt:** paste one line. It downloads the latest release from this repo, checks its SHA-256 against the release's checksums and installs it.

```bash
# macOS (Terminal)
curl -fsSL https://alijaipuri.github.io/tessera/install.sh | bash
```
```powershell
# Windows (PowerShell)
irm https://alijaipuri.github.io/tessera/install.ps1 | iex
```

Or download a file:

| Platform | File | What it is |
|---|---|---|
| macOS · Apple Silicon (M1 and later) | [**Tessera-mac-arm64.dmg**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-mac-arm64.dmg) | the full terminal and engine |
| macOS · Intel | [**Tessera-mac-x64.dmg**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-mac-x64.dmg) | the full terminal and engine |
| Windows 10 / 11 (64-bit) | [**Tessera-win-x64.exe**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-win-x64.exe) | the full terminal and engine |
| Android 7+ | [**Tessera-android.apk**](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-android.apk) | phone app: live markets, options desk, track record |
| iPhone / iPad | [**Open in Safari**](https://alijaipuri.github.io/tessera/app/) › Share › *Add to Home Screen* | the same phone app, installed from the web |
| iPhone (sideload) | [Tessera-ios-unsigned.ipa](https://github.com/alijaipuri/tessera/releases/latest/download/Tessera-ios-unsigned.ipa) | native iOS build for AltStore / Sideloadly (they sign it with your Apple ID) |

On a computer, first launch downloads three weeks of history and trains the models (about 5–10 minutes, once).

**"Tessera can't be opened because Apple cannot check it"?** The downloads aren't signed with a paid Apple Developer ID or Windows certificate yet, so files downloaded *in a browser* get a one-time warning. The one-line installer avoids it. If you already downloaded the `.dmg`:
- **macOS 15+:** open Tessera once, then **System Settings › Privacy & Security › Open Anyway**. Or in Terminal: `xattr -dr com.apple.quarantine /Applications/Tessera.app`
- **Windows:** on the SmartScreen dialog, click **More info › Run anyway**. No administrator rights needed.
- **Android:** allow your browser to install apps when it asks (Settings › Apps › Special access › Install unknown apps).

The build pipeline is ready for real signing: add an Apple Developer ID as repository secrets and every macOS build is signed and notarized automatically, with no warning at all (see [`.github/workflows/apps.yml`](.github/workflows/apps.yml)).

Your models, settings, keys and trades stay in a private folder in your account (`~/Library/Application Support/Tessera` or `%APPDATA%\Tessera`), never inside the app. The engine only listens to this computer and stops when you close the window. All builds and checksums: [releases](https://github.com/alijaipuri/tessera/releases).

## Use it

| | How | What you get |
|---|---|---|
| **Watch it** | [Video walkthrough](https://alijaipuri.github.io/tessera/?v=6#watch) | 2½ minutes of the full terminal running on live data, in chapters. |
| **Desktop app** | [Download](#download) for macOS or Windows | The full terminal in its own window, with your data kept on your computer. |
| **Phone app** | [Android APK](#download) · [iPhone (Safari › Add to Home Screen)](https://alijaipuri.github.io/tessera/app/) | Live markets, the options volatility desk and the verified track record. Read-only: it places no orders. |
| **Live demo** | Open **[alijaipuri.github.io/tessera](https://alijaipuri.github.io/tessera/?v=6)** | Live prices in your browser, the published track record, calibration and the self-improvement history. Nothing to install. |
| **In your browser** | [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/alijaipuri/tessera?quickstart=1) | GitHub builds Tessera on a cloud machine, trains on the last 21 days of six markets (about 5 minutes) and opens the terminal. Markets start out unvalidated, so it watches until a model earns the right to trade. Free within GitHub's monthly Codespaces allowance. |
| **From source** | [Quickstart](#quickstart) below, or Docker | Everything, including accounts for sharing it with others. |

> Live market data comes from public exchange APIs. Bybit isn't available in some countries (including the US); there the website's demo falls back to Coinbase prices, and the terminal needs a network where Bybit is reachable.

> *Tessera* (Latin): one small tile of a mosaic. Tessera assembles one picture from many small, verifiable pieces:
> five venues, six questions, four models, and a hash-chained record of every forecast it has made.

![Terminal](docs/img/terminal.png)

Everything runs on **real, live data**. Nothing is synthetic except the HFT simulator, which is labelled as such.

| Desk | What it does | Data |
|---|---|---|
| **Forecast harness** | Every closed 5-minute bar, 4 models answer 6 probabilistic questions for every symbol. The market labels each answer an hour later, and it's scored (calibrated vs base rates, bootstrap CIs, independent windows only). Validated edges trade on paper, or on Bybit **demo/testnet**. | Bybit REST + WS, 12 perps (crypto, gold, US stocks), funding |
| **Self-improvement** | Champion/challenger loop: mutated models run **in shadow** on live bars and are promoted only on a Bonferroni-corrected paired bootstrap win. Tick models learn online (RLS + fixed-share ensemble). | the harness's own forecasts |
| **Microstructure** | 5 venues streamed and clock-corrected: consolidated BBO, cross-venue lead-lag in exchange time, multi-level OFI, learned queue model / microprice, Kyle's λ, VPIN, Hawkes self-excitation, walls, liquidations, block trades | Bybit, Binance perp+spot, OKX, Coinbase WebSockets |
| **Tick alpha + shadow MM** | 100 ms prequential return model (IC by horizon with CIs, tradability after fees), and a GLFT market maker simulated against the *real* queue with latency | same |
| **Options desk** | Live implied-vol surface from 1,000+ options: Black-76 implied vols from bid/ask, a **raw-SVI smile per expiry**, the 10Δ/25Δ/ATM desk grid with risk reversals and butterflies, term structure and forward vols, **static-arbitrage checks** (Durrleman butterfly condition, calendar, put-call parity and spread/fly crossings after fees), the **risk-neutral density** (P(price > X at expiry)), dealer gamma by strike, realized vs implied vol | Deribit (Bybit fallback), public |
| **Pre-trade risk gateway** | Ten independent checks on every live order before it is sent (kill switch, allowlist, stale data, price collar, fat finger, gross exposure, order throttle, duplicates, daily loss), each timed, every decision logged; a daily-loss breach trips the kill switch. Dry-run tester in the UI | live quotes + the book |
| **Execution** | Smart order routing over live depth (fee-inclusive), Almgren–Chriss calibrated live, capped IOC entries, managed exits, backstop stops, kill switch, implementation shortfall, markouts | Bybit/Binance/Coinbase depth; Bybit demo API |
| **Strategy lab** | Backtest an idea the way a risk committee would: **Deflated Sharpe, PSR, MinTRL, PBO (CSCV)**, walk-forward, cost sensitivity, IC decay, capacity from the live book. Upload your own signal as CSV. | years of Bybit history + funding |
| **Forecast arena** | The same scoring engine on non-market forecasts: weather services (by lead time) and prediction-market crowds | Open-Meteo previous-runs, Manifold |
| **Native core** | C++ limit order book (ctypes), benchmarked against the Python book on the same 300k-message stream | — |
| **Verifiable record** | Every live forecast is written to a SHA-256 hash chain when it is issued, an hour before its outcome. Publish the head hash and anyone can check later that no forecast was rewritten. | the harness's own forecasts |
| **Alerts** | In-app inbox (trades, validation gained/lost, drift alarms, promotions, engine errors) with optional push to Telegram or a Discord/Slack webhook | — |
| **Portfolio risk** | Correlation of hourly returns, gross/net and BTC-beta exposure, parametric and historical VaR of the open book | Bybit bars |
| **Academy** | 14 lessons, each tied to a live screen | — |
| **HFT simulator** | Agent-based exchange + ITCH 5.0 feed handler + GLFT market maker (the original lab, at `/hft`) | synthetic, labelled |

```bash
pip install -r requirements.txt
python -m tessera harness backfill --days 35     # ~8 min: history + funding → walk-forward → data/harness/
python -m tessera serve                         # http://localhost:8000  (press / for the command line, F1–F12 for screens)
```

---

## Results (all out of sample, from this repo's own runs)

### Forecast harness: 35 days, 12 instruments, 8,052 independent windows per question

Skill = improvement in the ranked probability score over the **trailing base rates the model was shown**, with a 90% bootstrap CI.

| Question | LOGIT | GBM | ENS (simplex blend) | **EVO** (self-improved) | EVO AUC |
|---|---|---|---|---|---|
| Direction ↑ (1h) | +0.05% [−0.06, +0.15] | −0.11% [−0.31, +0.05] | −0.09% [−0.28, +0.06] | −0.11% [−0.30, +0.05] | 0.486 |
| Long bracket hits target first | **+2.61%** [2.24, 3.02] | **+3.31%** [2.90, 3.73] | **+3.54%** [3.12, 3.98] | **+3.27%** [2.87, 3.66] | 0.619 |
| Short bracket | **+1.64%** | **+2.44%** | **+2.47%** | **+2.44%** [1.98, 2.83] | 0.656 |
| Big move (\|z\| > 1.5) | **+2.07%** | **+2.64%** | **+2.83%** | **+2.63%** [1.82, 3.41] | 0.639 |
| Mean reversion to EMA20 | **+10.10%** | **+21.51%** | **+21.34%** | **+21.50%** [20.23, 22.71] | 0.780 |
| Return distribution (5 bins) | **+0.84%** | **+0.88%** | **+1.05%** | **+0.88%** [0.68, 1.06] | — |

* **Direction is not forecastable** at 1 hour with these features. Every model says so, and the calibrator shrinks it to base rates.
* **Volatility-shaped questions carry significant skill**: brackets, big moves, mean reversion. The ensemble is best on 4 of 6 questions.
* **Self-improvement.** 14 challengers were tested in 35 days. One was promoted (GBM learning rate 0.05 → 0.025, +0.035 log-loss per window,
  CI [0.012, 0.056], significant after Bonferroni correction), and 13 were retired: 7-day windows, ExtraTrees, dropping momentum, cross-sectional
  ranks and others. Most ideas don't work, and the loop is built to say so.
* **Probes:** nested-bracket violations 0.02%, direction/bracket agreement 77%, mirror gap 0.015.

**Paper trading (strict mode, every gate on):** 41 trades, **+$153.56 (+1.54%)**, win rate 51%, average +0.05R, profit factor 1.37,
max drawdown $213, implementation shortfall 2.0 bp. The previous version, without events, funding, dynamic sizing, break-even
and caps, lost −$178 over 9 trades on the same data. **41 trades isn't proof.** The 90% bootstrap interval on average R is [−0.22, +0.31], so it still spans zero, and
the dashboard says so. Baselines over every window after costs: always-long −0.32R, always-short −0.25R, model side −0.27R (gross +0.015R vs 0.29R of costs).
The edge appears only once the gates select a small subset of windows.

![Evaluation](docs/img/eval.png)
![Models](docs/img/models.png)

### Strategy lab (example: BTC time-series momentum, hourly, 1 year, 6 trials)

Sharpe **1.71** [0.17, 3.36] and walk-forward Sharpe **1.30** look great, but the **Deflated Sharpe is 0.47**: six trials of pure noise would
produce a best Sharpe of about 1.79. Verdict: **DO NOT DEPLOY**. Funding carry (4 trials) reaches a DSR of 0.90, close but still short.

![Lab](docs/img/lab.png)

### Microstructure (live, measured from this machine)

* Feed latency (exchange → here, clock-corrected): Bybit **139 ms** p50, Binance perp **126 ms**, Coinbase **222 ms**. Raw p50 is 39–131 ms.
* **Lead-lag:** Binance perp and OKX move **in sync with Bybit at 20 ms resolution**. Coinbase spot **lags by ~160 ms** (arrival) / ~76 ms (exchange time).
* **Queue model:** P(next mid move up) goes from **~5% at L1 imbalance −0.9 to ~88% at +0.9**, a calibrated microprice learned online.
* **Cross-venue arbitrage:** 2,000 Bybit↔Binance crosses in an hour, max 3.4 bp gross, **0 profitable after taker fees**. Fees are the moat.
* Tick engine: p50 2.5 ms / p99 11.5 ms per 100 ms step (5 venues, 3 coins, 8 experts × 7 horizons).

![Micro](docs/img/micro.png)

### Options desk (BTC, Deribit, 16 Dec 2026)

* **1,032 live options across 11 expiries.** The SVI smiles fit the bid/ask mids to **0.2–1.9 vol points RMS**. 25Δ risk reversals sit at **−13 to −20 vol points** (puts bid over calls on every expiry), and ATM vol falls from 85 (1 day) to 61 (9 months).
* **No static arbitrage:** every fitted smile satisfies Durrleman's condition and total variance rises with maturity. On the raw quotes, 0 of 445 put-call parity pairs and 0 of 772 call-spread and butterfly quotes cross after taker fees (the cheapest parity trade costs about $70–150). That is what a healthy market should show, and it is checked live.
* **Volatility risk premium:** 30-day ATM implied **69.6** against realized **81.1** over the past 30 days. Options were cheap to recent history that day.
* The maths is tested: put-call parity, Greeks against finite differences, SVI recovering a known smile, the Gatheral–Jacquier arbitrage example flagged, and a density that integrates to 1 and prices the forward.

![Options desk](docs/img/options.png)

### Execution

* **Pre-trade risk gateway:** ten checks in about **50 µs** per order. A $50k order 200 bp off the mid is rejected on three counts at once (price collar, fat finger, gross exposure).
* **SOR**, $1M BTC buy: routed **5.78 bp** all-in (78% Binance perp, 22% Bybit perp) vs 6.11 bp at the best single venue. Coinbase spot's 60 bp taker fee rules it out despite good depth.
* **Almgren–Chriss**, $5M BTC over 30 min: σ 1.56 bp/√s from live bars, η fitted to the live book walk, γ from Kyle's λ. The frontier runs from TWAP (σ ≈ 37 bp) to front-loaded (σ ≈ 6 bp) for +1.1 bp of expected cost.
* **Native core:** C++ book **p50 ≈ 42 ns** (the clock-resolution floor on Apple silicon) / p99 208 ns at **15M ops/s**, vs Python 416 ns / 1.1M ops/s.
  That is a **~10× speed-up**, with the final BBO verified identical.

![Execution](docs/img/exec.png)

### Forecast arena

* **Weather** (8 cities, 60 days, hourly rain > 0.1 mm): day-1 rain probabilities have Brier skill **+27%** [15, 36] over climatology and AUC 0.97,
  but **day 2–5 hourly probabilities score below climatology** (they're over-confident at hourly resolution), while AUC stays 0.90–0.95. Ranking
  is not the same as calibration.
* **Prediction markets** (139 resolved Manifold markets, crowd probability 7 days before close): Brier skill **+48%** [34, 59], AUC 0.93, ECE 0.11.

![Arena](docs/img/arena.png)

---

## How Tessera compares with Calibrain Harness

Tessera's forecast harness is inspired by [Calibrain Harness](https://github.com/zadescoxp/calibrain-harness) (MIT): ask models
structured questions every bar, score them against base rates, and trade only validated edges. Tessera is an independent
implementation (no Calibrain code) that keeps that discipline and extends it in every direction:

| | Calibrain Harness | Tessera |
|---|---|---|
| Forecasters | LLMs via API (per-call cost, non-deterministic) | local logit / GBM / simplex ensemble / **self-evolving champion**. Free, deterministic, 4 models × 12 symbols every bar |
| Questions, scoring, base rates, w-calibration, validation gates, drift (Page-Hinkley) | ✓ | ✓ (same ideas, independent windows, bootstrap CIs) |
| Consistency probes, baselines, edge vs cost, runs, report export | ✓ | ✓ + base-rate-only control policy, break-even cost per symbol |
| Event triggers, regime filters, dynamic sizing, caps, break-even, maker entries, funding | ✓ | ✓ |
| Demo/testnet execution, kill switch, keys dialog | ✓ | ✓ (demo/testnet allow-list hard-coded; keys 0600, never sent to the browser) |
| News, liquidation tape, derivatives | ✓ | ✓ + **market-labelled** headline IC |
| Self-improvement | — | **champion/challenger with multiple-testing control**; online RLS experts |
| Multi-venue order flow | roadmap | **5 venues live**, clock-corrected lead-lag, consolidated BBO, cross-venue arb monitor |
| Microstructure models | Hawkes, queue model | + OFI/MLOFI, Kyle's λ, VPIN, markouts by size, walls |
| Tick-level alpha and market making | — | prequential tick alpha, shadow GLFT MM against the real queue |
| Backtest overfitting | — | **Deflated Sharpe, PSR, MinTRL, PBO/CSCV**, walk-forward, capacity |
| Execution research | execution-quality stats | + **SOR**, **Almgren–Chriss**, implementation shortfall |
| Beyond markets | — | **Forecast arena** (weather, prediction markets) |
| Performance engineering | — | **C++ order book** benchmark, HFT simulator with ITCH 5.0 |
| Track record | — | **hash-chained forecast ledger** with one-click verification |
| Notifications | — | alert inbox + Telegram / Discord / Slack push |
| Portfolio risk | caps | + correlation matrix, BTC beta, VaR (parametric + historical) |
| Multi-user | — | accounts, roles, invite codes, audit log, read-only public mode |
| Options & volatility | — | **live SVI vol surface**, desk grid, arbitrage checks, risk-neutral density, dealer gamma |
| Pre-trade risk controls | kill switch, caps | + **independent risk gateway**: 10 timed checks per order, throttle, price collar, daily-loss auto-kill |
| Desktop | Electron app | native app for **macOS (Apple Silicon + Intel) and Windows**, one-line checksum-verified installers |
| Phone | — | **Android app, iOS app** (web install or sideload) and an installable web app |

---

## Architecture

```mermaid
flowchart LR
  subgraph Live["Live data"]
    BR["Bybit REST<br/>bars, funding, OI, ratios"]
    WS["WebSockets: Bybit · Binance perp/spot · OKX · Coinbase"]
    EXT["RSS · Fear&Greed · Open-Meteo · Manifold"]
  end
  BR --> H["Forecast harness<br/>harness/engine.py"]
  H --> EVO["Champion / challenger<br/>harness/evolve.py"]
  H --> RISK["Policy, sizing, caps<br/>break-even, funding"]
  RISK --> PAPER["Paper book"] & EXE["Bybit demo/testnet executor<br/>broker/"]
  WS --> HUB["Feed hub<br/>feeds/hub.py"] --> ME["Microstructure engine<br/>micro/engine.py"]
  ME --> TA["Tick alpha (RLS + fixed-share)"] & SH["Shadow GLFT MM"] & HK["Hawkes · Kyle λ · VPIN · lead-lag"]
  BR --> LAB["Strategy lab<br/>lab/ (DSR, PBO, WF)"]
  WS --> X["SOR · Almgren–Chriss<br/>lab/execution.py"]
  EXT --> AR["Forecast arena<br/>arena/"] & NW["News IC<br/>harness/news.py"]
  H & ME & LAB & X & AR & NW --> API["FastAPI /api/t, /api/x"] --> UI["Terminal (vanilla JS, canvas, lightweight-charts)"]
  CPP["C++ order book<br/>native/"] --> API
```

| Package | Highlights |
|---|---|
| `harness/` | features + causal events + settled funding + cross-sectional ranks; mirror-averaged models; w-calibration on independent windows; bootstrap validation; Page-Hinkley; dynamic sizing (confidence × vol × drawdown × correlation); IOC cap / maker entries; break-even; funding; runs; probes; baselines; Markdown report; ASK on any perp |
| `harness/evolve.py` | mutations (hyper-params, feature groups, family, window); shadow predictions on live bars; paired bootstrap on total log-loss; Bonferroni α-spending; promotion/retirement lineage |
| `feeds/hub.py` | asyncio WebSocket hub, L2 books, NTP-style clock sync per venue (lowest-RTT sample), latency percentiles |
| `micro/` | 20 ms / 100 ms grids, MLOFI, queue model, Kyle's λ, VPIN, numba Hawkes profile likelihood, lead-lag with LLR, TickAlpha, ShadowMM |
| `lab/` | strategy families, CSV signals, funding-aware P&L, PSR/DSR/MinTRL/PBO, walk-forward, capacity (square-root law), SOR, Almgren–Chriss |
| `broker/` | HMAC-signed Bybit v5 client restricted to `api-demo` / `api-testnet`; executor with capped IOC, backstop, managed exits, kill |
| `native/` | `book.cpp`: flat tick array, intrusive FIFO, open-addressing id map with rehash; `pb_replay` times ops inside C++ |
| `arena/` | weather and prediction-market calibration with the same scores |

---

# HFT Lab

![HFT Lab](docs/img/live.png)

Tessera's HFT lab is a self-contained high-frequency trading research stack. It simulates a realistic
order-driven market, records it as a byte-exact **NASDAQ TotalView-ITCH 5.0** feed, rebuilds the book from
that feed, and runs an optimal market-making strategy inside the same L3 book. That means real queue position,
real latency races and real adverse selection. Everything is measured: tick-to-book latency percentiles, out-of-sample
alpha, P&L decomposition, markout curves, and controlled experiments on latency, toxicity and risk aversion.

```
python -m tessera demo      # whole HFT pipeline end to end (~1.5 min)
```

## Headline results

All numbers are from the commands above on an Apple-silicon laptop; backtests average 5 seeds with common random numbers.

| Component | Result |
|---|---|
| **Feed handler** (pure Python) | **1.10 M msgs/s** · decode + L3 update **p50 667 ns · p99 1.1 µs · p99.9 2.3 µs** |
| **Book reconstruction** | rebuilt book from the ITCH file **exactly matches** the exchange-side book (verified on every run) |
| **Matching engine** | **p50 541 ns · p99 1.6 µs** per op (limit / cancel / market mix) |
| **Alpha research** | best out-of-sample **IC 0.20** (0.5 s horizon, ridge, 5-fold walk-forward with embargo); gradient boosting **overfits** past 0.5 s |
| **Market maker** (30 min, γ = 0.5) | **$1,932** P&L · 2,789 fills · 383k shares · max drawdown $127 |
| **Latency is alpha** | **$1,127 @ 1 µs → $883 @ 1 ms** (−22%); the knee sits at the snipers' ~300 µs reaction time |
| **Adverse selection** | informed flow 0× → 3×: naive MM **$1,386 → $700** while its 1 s markout falls 0.41 → 0.08 ticks |
| **Online alpha** | lifts 1 s markout **0.28 → 0.36** ticks/share; P&L about even in the default regime, **+34%** under 3× toxic flow |
| **Risk aversion** | γ 0.05 → 0.5: **−5% P&L for +50% Sharpe and −44% drawdown** |

![Backtest suite](docs/img/backtest.png)

---

## Architecture

```mermaid
flowchart LR
  subgraph Exchange["Agent-based exchange (sim/market.py)"]
    FV["Fair value<br/>diffusion + public news jumps"] --> LP["Liquidity providers"]
    FV --> INF["Informed takers<br/>(news leaks 1 s early)"]
    FV --> SN["Latency-arb snipers<br/>~300 µs"]
    NT["Noise takers"]
    LP & INF & SN & NT --> ME["L3 book + matching engine<br/>(book/orderbook.py)"]
  end
  ME -- "every event" --> ITCH["ITCH 5.0 encoder"] --> FILE[("session.itch")]
  FILE --> FH["Feed handler<br/>(itch/replay.py)"] --> BOOK["Reconstructed book"]
  BOOK --> RES["Alpha research<br/>(research/alpha.py)"]
  BOOK --> LAT["Latency lab<br/>(bench.py)"]
  ME -- "market data + feed latency" --> MM["GLFT market maker<br/>(strategy/glft.py)"]
  MM -- "orders + order latency" --> ME
  MM --> ACC["P&L decomposition, markouts<br/>(sim/account.py)"]
  ACC & ME --> UI["FastAPI + WebSocket<br/>live dashboard"]
```

| Module | What it does | Things worth talking about |
|---|---|---|
| `book/orderbook.py` | L3 book, price-time priority matching | integer prices; intrusive doubly linked lists per level give O(1) cancel; sorted price arrays via `bisect` (cache-friendly, beats trees at realistic level counts); partial cancel keeps priority, replace loses it |
| `itch/protocol.py` | ITCH 5.0 binary encode/decode | big-endian `struct` layouts for S, R, A, F, E, C, X, D, U, P; 6-byte timestamps; length-prefixed framing identical to NASDAQ's sample files; streaming `.gz` reader for multi-GB real files |
| `itch/replay.py` | feed handler | inlined dispatch on the type byte, pre-bound unpackers, per-message latency histograms, symbol filtering |
| `sim/market.py` | agent-based exchange | event-driven with ns timestamps; separate RNG streams so every strategy variant sees the **identical** fair-value path (common random numbers → low-variance A/B tests); public-news race between snipers and the MM (Budish, Cramton & Shim 2015) |
| `strategy/glft.py` | optimal market making | Guéant–Lehalle–Fernandez-Tapia closed form; **online calibration** of σ (EW realised variance) and A, κ (log-linear fit of fill intensity vs. depth); **RLS online alpha** on imbalance, microprice, OFI (Cont–Kukanov–Stoikov) and trade flow; toxicity-based widening; news reaction; hard inventory limits |
| `sim/account.py` | accounting | P&L = spread capture + rebates + inventory; markout curves at 0–10 s; annualised Sharpe; drawdown |
| `research/alpha.py` | alpha research | lookahead-free 100 ms sampling; walk-forward with embargo; IC, rank IC, hit rate, and **hit rate when the forecast beats half the spread** (the only tradeable part) |
| `backtest.py` | experiments | alpha comparison, latency sweep, toxicity sweep, run in parallel over all cores |
| `server/` | live dashboard | per-connection simulation streamed at 20 fps; zero-dependency canvas rendering |

---

## The strategy in one screen

GLFT optimal quotes for risk aversion γ, volatility σ and fill intensity λ(δ) = A·e^(−κδ):

```
c1 = (1/γ)·ln(1 + γ/κ)                                    # half-spread
c2 = sqrt( σ²γ/(2κA) · (1 + γ/κ)^(1 + κ/γ) )              # inventory skew per lot

bid = s − c1 − c2·(q + ½)        ask = s + c1 − c2·(q − ½)
s   = mid + α(features) + news adjustment                  # reference price
```

The dashboard's **GLFT ENGINE** panel shows every term live: the quote geometry around the mid, the reservation price,
the calibrated σ̂ / κ̂ / Â, the λ(δ) fit, and the RLS alpha weights as they learn.

---

## The market model (and why it's built this way)

A market simulator is only useful if it produces the phenomena you want to study, for the right reasons:

* **Liquidity providers** lean only 35% of the way from the visible mid toward fair value, so the book lags information.
* **Informed traders** learn public news up to **1 s before** it is published and sweep liquidity on the wrong side of value.
  This leakage is the adverse selection, and the `toxicity` knob scales it.
* **Public news** (think: the index future just moved) triggers a **race**. Snipers fire IOCs about 300 µs later at everything
  priced on the wrong side of the new value; the market maker tries to reprice first. Faster than the snipers, you dodge;
  slower, you're picked off. That race is where the latency curve comes from.
* **Your orders live in the same L3 book**, so queue position and partial fills are exact rather than modelled.

Building it surfaced three real lessons, which are good interview material:
1. A first version gave the liquidity providers perfect knowledge of fair value. The book was then already efficient, so toxicity had no
   effect. Informed flow needs information the book doesn't have.
2. News jumps were first applied on the next market event, up to 7 ms late. Every race was then decided by event-queue
   order instead of latency, and the latency curve was flat. Event timing *is* the model in HFT simulation.
3. Comparing strategies on independent seeds was dominated by inventory noise. **Common random numbers** (a dedicated
   RNG for the fair-value path) turned noisy comparisons into clean ones.

---

## Research

![Research](docs/img/research.png)

Short-horizon microstructure signals in this market behave like they do on real equities: ICs of **0.1–0.2**, peaking
around 0.5–1 s and decaying after. The tree model fits the training folds well and **loses out of sample** beyond
0.5 s. That's why the live strategy uses a linear model updated online by recursive least squares instead.

## Latency lab

![Latency](docs/img/latency.png)

---

## Quickstart

```bash
pip install -r requirements.txt

# Terminal (live data)
python -m tessera harness backfill --days 35         # history + funding → walk-forward with self-improvement → data/harness/
python -m tessera harness backfill --symbols BTCUSDT,ETHUSDT,SOLUSDT --days 20   # any Bybit USDT perps
python -m tessera harness status                     # skill table + trades from saved state
python -m tessera serve                              # terminal at /, HFT simulator at /hft
TESSERA_LIVE=0 TESSERA_MICRO=0 python -m tessera serve   # offline: no live threads

# HFT simulator (synthetic)
python -m tessera demo                               # whole HFT pipeline end to end (~1.5 min)
python -m tessera generate --seconds 1800 --with-mm  # → data/session.itch
python -m tessera replay data/session.itch           # feed handler + book reconstruction check
python -m tessera bench data/session.itch            # latency lab
python -m tessera research data/session.itch         # alpha research
python -m tessera backtest --suite                   # latency & toxicity sweeps

python -m tessera site                                # refresh the website's snapshot (docs/data/snapshot.json)
pip install pywebview && python -m tessera app        # the desktop app, from source
python -m pytest -q                                   # 53 tests
```

**Terminal keys:** `/` command line (`ask SOL`, `lab momentum ETH 60`, `primary evo`, `alerts`, `notify`, `ledger`, `risk`, `config`, `keys`, `universe`, `run <label>`, `report`, `kill`),
F1–F11 for screens. **Demo trading:** open *Execution → Venue keys*, paste Bybit **Demo Trading** or **Testnet** API keys, then switch AUTO-TRADE on.
Keys are stored in `data/.env` (mode 0600) and never leave the server. The venue code refuses any other host.
**Real NASDAQ data** for the simulator tools: TotalView-ITCH 5.0 sample days from `https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/`.

## HFT Lab controls

* **Speed** 0.5–25×, pause, new seed, market maker on/off.
* **News ±2 ticks**: inject a public news shock and watch the snipers race your quotes on the heatmap.
* **Strategy**: γ, quote size, inventory limit, toxicity widening, round-trip latency (1 µs – 20 ms), alpha model, news reaction.
* **Market regime**: informed flow, private volatility, news rate, number and speed of snipers.

Things to try: set latency to 5 ms and toxicity to 3× and watch the 1 s markout go negative. Then switch the alpha model to
`online` with latency at 10 µs.

---

## Accounts, roles and hosting

Tessera runs in **local mode** until the first account exists: only this computer can use it, with full control.
Create an administrator and everyone (you included) signs in from then on:

```bash
python -m tessera user add alice --role admin       # or: Set up accounts… in the user menu (this machine only)
python -m tessera user invite --role member          # one-time invite code for a beta user (also in Users & invites)
python -m tessera user list
```

| Role | Can |
|---|---|
| **admin** | everything: trading controls, kill switch, venue keys, configuration, universe, alert delivery, users and invites, audit log |
| **member** | every research screen, the strategy lab, ledger verification, trade history export |
| **public viewer** | read-only terminal, if the server sets `TESSERA_PUBLIC=1` (for a public demo) |

* Passwords are hashed with scrypt; sessions are random 256-bit tokens stored only as SHA-256, sent in an HttpOnly, SameSite=Strict cookie (Secure over HTTPS). Repeated failed sign-ins are throttled.
* Every state-changing request needs the `X-Tessera` header, which cross-site pages cannot send, and is written to an **audit log** (who, from where, what, result). Secrets are never logged.
* Requests that arrive through a reverse proxy are never treated as "local", so putting Tessera behind nginx or Caddy can't open local mode to the internet.
* The application database (`data/tessera.db`, SQLite, owner-only) holds users, sessions, invites, the audit log, alerts and the trade history (`/api/x/history?fmt=csv`).
* `TESSERA_MAX_SIMS` (default 4) caps concurrent simulator sessions, since each one uses a CPU core.

**Docker:**
```bash
docker compose up -d --build
docker compose run --rm tessera python -m tessera harness backfill --days 35
docker compose run --rm tessera python -m tessera user add alice --role admin
```
Put HTTPS in front of it (Caddy or nginx) before exposing it beyond your machine; the compose file binds to localhost only.

## Honest limitations

**Terminal**
* 35 days is one market regime, and 12 correlated symbols are not 12× independent evidence. The strict-mode P&L (41 trades) is not yet statistically distinguishable from zero.
* Paper fills use top of book plus modelled slippage; live mode walks the real book for a typical ticket. Maker fills in backfill assume a fill when price trades through, which is optimistic about queue position.
* The demo/testnet executor is built to Bybit's v5 spec and signs requests correctly (checked against Bybit's 401 for dummy keys), but **has not been run with real demo keys from this machine**. Test it with small size first.
* Feed latencies include this machine's network path; a colocated setup would be 100× faster. OKX's REST clock was unreachable from here, so its latency is shown raw only.
* Headline sentiment uses a transparent lexicon, not a language model. It is a baseline, and its IC isn't significant yet.
* The forecast ledger proves nothing on its own machine (a chain can be rebuilt end to end). It proves no later edits only once the head hash is published somewhere you don't control.
* The C++ median is at the clock-resolution floor (~42 ns on Apple silicon); throughput is the more reliable number.
* **Options desk:** Black-76 with zero rates (true for these coin-settled venues, approximate otherwise). The risk-neutral density includes the risk premium traders pay, so it is not a forecast. Dealer gamma assumes dealers are long calls and short puts; the real split is not public. Quotes are 20-second snapshots, not a streaming book.
* **Risk gateway:** it sits in front of the harness's own orders. Orders typed directly on the exchange's website don't pass through it.
* **Apps:** the desktop builds are ad-hoc signed, not notarized (that needs a paid Apple Developer ID), so a browser download warns once; the one-line installer doesn't. The iPhone app installs from Safari or by sideloading, because publishing to the App Store also needs a paid Apple account. The phone app is read-only.

**HFT Lab**

* **Synthetic market.** The agent-based exchange reproduces known stylised facts (spread, depth, adverse selection, latency
  races) but isn't calibrated to a specific stock. The replay and research tools do run on real ITCH files.
* **Sharpe ratios** are annualised from 1-second P&L over short sessions, so they are inflated and should only be compared
  with each other. HFT Sharpes are high, but not this high.
* **Python latency.** Sub-microsecond medians in Python come from careful data structures, but the tails (p99.9, max) are
  GC and allocator noise. Production engines are C++/Rust with pre-allocated pools and no heap on the hot path.
* Single venue, single instrument. Order reconciliation happens at the exchange side when the strategy's orders arrive.

## Roadmap

- [x] C++ order book core (ctypes) with benchmark (done; pybind11 + SPSC ring buffer next)
- [x] Multi-venue live feeds, lead-lag and smart order routing (done, on real venues)
- [x] Hawkes order flow calibrated to real trades (done, live)
- [ ] Queue-position backtester directly on historical ITCH / Bybit L2 replays
- [ ] Reinforcement-learning market maker benchmarked against GLFT in the shadow simulator
- [x] Options surface (Deribit): SVI smiles, arbitrage checks, risk-neutral density (done, live)
- [x] Pre-trade risk gateway (done)
- [x] Android and iOS apps (done)
- [ ] Volatility forecasting (HAR-RV / GARCH) scored against implied vol
- [ ] App Store / notarized builds once an Apple Developer ID is available

## References

* Guéant, Lehalle & Fernandez-Tapia (2013). *Dealing with the inventory risk: a solution to the market making problem.*
* Avellaneda & Stoikov (2008). *High-frequency trading in a limit order book.*
* Cont, Kukanov & Stoikov (2014). *The price impact of order book events.*
* Budish, Cramton & Shim (2015). *The high-frequency trading arms race.*
* Stoikov (2018). *The micro-price.*
* NASDAQ TotalView-ITCH 5.0 specification.
* Bailey & López de Prado (2012). *The Sharpe ratio efficient frontier* (PSR, MinTRL); (2014) *The deflated Sharpe ratio.*
* Bailey, Borwein, López de Prado & Zhu (2015). *The probability of backtest overfitting* (CSCV).
* Almgren & Chriss (2000). *Optimal execution of portfolio transactions.*
* Kyle (1985). *Continuous auctions and insider trading.* Easley, López de Prado & O'Hara (2012). *Flow toxicity and liquidity (VPIN).*
* Hawkes (1971); Bacry, Mastromatteo & Muzy (2015). *Hawkes processes in finance.*
* Herbster & Warmuth (1998). *Tracking the best expert* (fixed share).
* Gneiting & Raftery (2007). *Strictly proper scoring rules.*
* Page (1954). *Continuous inspection schemes* (Page-Hinkley).
* Calibrain Harness, github.com/zadescoxp/calibrain-harness (MIT), the inspiration for the forecast-harness discipline.
* Typefaces: Cormorant Garamond, IBM Plex Sans and IBM Plex Mono (SIL Open Font License), served locally.
* Data: Bybit, Binance, OKX and Coinbase public APIs; Open-Meteo (CC BY 4.0); Manifold Markets API; alternative.me Fear & Greed; CoinDesk / Cointelegraph / Decrypt RSS.
