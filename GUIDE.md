# Tessera guidebook

**Part 1** shows you how to use Tessera, step by step. **Part 2** is the reference: every screen, panel and button.
If you are on the public web version you are a **guest**: you can look at everything, but buttons that change
settings or trading are disabled.

**Part 1, how to use it:** [Get Tessera](#1-get-tessera) · [First launch](#2-first-launch) · [Read the Markets screen](#3-read-the-markets-screen-in-60-seconds) ·
[Is the model any good?](#4-check-whether-the-model-is-any-good) · [Follow the paper trades](#5-follow-the-paper-trades) ·
[Ask about any market](#6-ask-about-any-market) · [Options questions](#7-ask-the-options-market-a-question) ·
[Backtest an idea](#8-backtest-your-own-idea) · [See how pros trade](#9-see-how-professional-desks-look-at-a-market) ·
[Change the settings](#10-change-the-strategy-settings) · [Demo trading](#11-connect-a-practice-trading-account-optional) ·
[Alerts](#12-get-alerts-on-your-phone) · [Share it](#13-share-it-with-others) · [Learn](#14-learn-the-ideas) · [Troubleshooting](#troubleshooting)

**Part 2, reference:** [How it works](#how-it-works) · [Six questions](#the-six-questions) · [Four models](#the-four-models) ·
[Top bar](#top-bar-every-screen) · [Screens](#the-screens) · [Command line](#command-line) ·
[Dialogs](#settings-and-dialogs) · [Accounts](#accounts) · [Safety](#safety) · [Other apps](#the-other-apps) · [Words](#words-you-will-see)

# Part 1: how to use Tessera

### 1. Get Tessera

| You want | Do this |
|---|---|
| To just look | Open the website, <https://alijaipuri.github.io/tessera/>, and click **● Live terminal** in the top menu. Nothing to install; read-only. |
| The full app on a Mac | Open Terminal and paste `curl -fsSL https://alijaipuri.github.io/tessera/install.sh \| bash`. It installs to Applications and opens. |
| The full app on Windows | Open PowerShell and paste `irm https://alijaipuri.github.io/tessera/install.ps1 \| iex` |
| It on your phone | Android: download **Tessera-android.apk** from the website and allow the install. iPhone: open the website's phone app in Safari, then Share › **Add to Home Screen**. |

### 2. First launch

1. Open Tessera. The first time, it shows **Preparing Tessera for first use**.
2. It downloads 21 days of 5-minute prices for 12 markets, then trains and tests its four models. This takes about 10 minutes, once.
3. When the bar reaches **Ready**, the terminal opens on the **Markets** screen and the status in the top-left says **LIVE · paper**: live prices, pretend money.
4. Leave it running. Every 5 minutes a new bar closes and the models make fresh forecasts; it gets more interesting over the first hours.

### 3. Read the Markets screen in 60 seconds

1. **Pick a market** in the watchlist on the left (BTC is selected first). A ◆ means the model has proven itself on that market and may trade it.
2. **Look at the chart.** Switch candle size with **1m 5m 15m 1h 4h**. Green ▲ and red ▼ marks are the model's longs and shorts; dashed lines are the stop and target it is pricing.
3. **Read the Model signal** (top right):
    * **Direction P(up, 1h)**: the chance the price is higher in an hour. 50% = no idea; the blue bar against the base rate shows whether it leans.
    * **EV long / EV short**: the expected result of a trade after fees, in R (1R = the amount risked). It needs to beat the threshold (e.g. 0.10R) to trade.
    * **PASS / TRADE** with the reason, e.g. "EV −0.20R < 0.10R" means the trade isn't worth its costs, so it passes.
4. **Check the Paper account** under it: equity, return and win rate of the pretend $10,000.
5. **Scroll the Decisions tab** under the chart to see what the model decided for every market this bar, and why.

> Most of the time the answer is PASS. That's the point: Tessera only trades when the numbers clear the costs.

### 4. Check whether the model is any good

1. Open **Evaluation (F2)**. Pick a question (start with **Long bracket**) and a model (start with **EVO**).
2. **Reliability**: the dots should sit near the diagonal. When it says 30%, it should happen about 30% of the time.
3. **Log-loss reduction vs climatology**: above zero means it beats simply guessing the usual rate.
4. **EV ranking**: the bars should rise from left to right. Forecasts it rated better really did better.
5. Open **Validation (F3)**: **Per-symbol skill** shows each market's skill with a 90% confidence range. Only markets whose whole range is above zero get a ◆.
6. Watch **Page-Hinkley drift**. If the line crosses its limit, the model has started doing worse on that market, and trading there pauses.

### 5. Follow the paper trades

1. Open **Trades (F4)**.
2. **Equity curve**: the pretend account over time. **R multiples**: each trade's result in units of risk.
3. **Trade log**: every trade with entry, exit, why it closed (target, stop or time) and P&L.
4. **Missed entries**: trades it wanted but skipped (price moved too far, risk limit). It's honest about what it couldn't get.
5. **Portfolio risk**: how correlated the open trades are and the value at risk, so you can see it isn't secretly making one big bet.

### 6. Ask about any market

1. Press **/** and type `ask SOL` (or any coin), then Enter.
2. You get an instant forecast with consistency probes. Click **Open chart** to jump to that market.
3. `sym ETH` opens a market on the Markets screen directly.

### 7. Ask the options market a question

1. Open **Options (F12)**. Choose **BTC** or **ETH** and an expiry date.
2. Under **Market-implied distribution**, type a price into **Price at expiry above** and click **Ask**. You get the chance the options market assigns to it ending above that price.
3. Read the top cards: **implied vs realised** volatility (are options cheap or dear?), **risk reversal** (negative = people pay for crash protection) and **implied move** (the ± range priced in).

> This is what traders pay for protection, not a prediction.

### 8. Backtest your own idea

1. Open **Lab (F10)**.
2. Fill in **Symbol** (e.g. SOLUSDT), **Bars** (e.g. 1h), **Days** (e.g. 365) and a **Strategy** family, or choose **my signal (CSV)** and paste your own `timestamp,position` lines.
3. Click **Run**. It charges fees, half-spread and funding.
4. Read it like a risk committee:
    * **Deflated Sharpe / PSR**: is the best result still significant after counting how many settings were tried?
    * **PBO**: the chance the winner only won by luck. Lower is better; above 50% is a red flag.
    * **Cost sensitivity**: does the edge survive higher costs?
    * **Walk-forward**: settings chosen on the past and tested on the future. This is the honest number.
    * **Capacity**: how much money it could trade before its own trading eats the edge.

### 9. See how professional desks look at a market

* **Micro (F7)**: choose a coin and watch five exchanges at once. See who moves first (lead-lag), buying vs selling pressure, and big "walls" in the order book.
* **Alpha (F8)**: a 100-millisecond prediction model and a simulated market maker quoting against the real order book.
* **Execution (F9)**: under **Smart order router**, enter a coin, side and size, then **Route** to see the cheapest way to fill across venues. Under **Almgren–Chriss**, **Solve** gives the best schedule for a large order. **Check** in the risk gateway shows which of the 10 safety checks an order would fail.

### 10. Change the strategy settings

*(On your own copy: the desktop app or your own server. Guests can't.)*

1. Press **/**, type `config` and press Enter.
2. Change, for example, **Min EV (R)** (higher = pickier), **Risk per trade**, **Max positions** or **Daily loss limit**.
3. Give it a **New run label** so results from different settings stay separate, then click **Apply**.
4. Pick which model drives decisions with the **LOGIT / GBM / ENS / EVO** buttons (or `primary evo`). Switch **Explore** on only to collect data; it is not an edge.
5. To change which markets it trades: `universe`, pick 3 to 30, then **Rebuild with selection**.

### 11. Connect a practice trading account (optional)

1. Create a free **Bybit Demo Trading** or **Testnet** account and make an API key there.
2. In Tessera open **Execution (F9)** › **Venue keys…** (or `keys`), paste the key and secret, and **Save**. They stay on your computer only.
3. Click **Test connection**.
4. **AUTO-TRADE** sends the model's trades to that practice account. It's off by default, and Tessera can never reach a real-money account.
5. The **KILL** button (top bar) stops all new trades instantly.

### 12. Get alerts on your phone

1. Press **/**, type `notify` and press Enter.
2. Paste a Telegram bot token and chat ID, or a Discord/Slack webhook, and **Save**.
3. **Send test** to check. You'll be told about trades, validation changes, drift alarms and model promotions.

### 13. Share it with others

* Send the website link, <https://alijaipuri.github.io/tessera/>. Its **● Live terminal** button always points to the current live version.
* For a team on your own server: create an admin account, then make **invite codes** from the user menu. Members get the research tools; only admins can trade or change settings.

### 14. Learn the ideas

Open **Academy**: 14 short lessons (calibration, walk-forward testing, microstructure, options and more). Each has an **Open →** button that takes you to the live screen it explains.

### Troubleshooting

| Problem | Fix |
|---|---|
| Mac says the app "can't be opened" | Install with the one-line command in step 1 instead of the .dmg. Or right-click the app › **Open** › **Open**. |
| Windows SmartScreen warning | Click **More info** › **Run anyway**, or use the PowerShell one-liner |
| First-time setup fails with "not reachable" | The exchange blocks your network or country. Try another network. |
| Status says "catching up" | It's filling in bars missed while it was closed; give it a minute |
| Everything says PASS | Normal: no trade clears the costs right now. Check the Decisions tab for the reasons. |
| No ◆ on a market | The model hasn't proven skill there yet; it won't trade it until it does |
| The live terminal link doesn't open | The host machine is off. Use the desktop app, or try again later. |
| Buttons are greyed out | You're a guest on the public version; settings and trading are admin-only |

# Part 2: reference

## How it works

| Step | What happens | What it means |
|---|---|---|
| 1. Data in | Every 5 minutes Tessera pulls fresh prices for 12 markets: BTC, ETH, SOL, XRP, DOGE, BNB, HYPE, LINK, gold, NVIDIA, Tesla and Apple. | Real, live market data from the exchange's public API. |
| 2. Forecast | 4 models each answer 6 questions about the next hour for every market. | "Will it go up?", "Will a trade hit its target before its stop?" and so on. |
| 3. Decide | A paper trade opens only if the expected profit after fees and slippage clears a threshold, and the model has proven itself on that market. | Otherwise it records PASS and the reason. Most bars are passes, by design. |
| 4. Score | An hour later the market reveals the answer, and every forecast is graded. | Honest scorekeeping: you can see whether the models really know anything. |
| 5. Improve | New "challenger" models run in the background and replace the "champion" only if they win by a statistically significant margin. | The self-improving part. |
| 6. Record | Every forecast is sealed in a SHA-256 hash chain before its outcome is known. | Proof that no forecast was edited afterwards. |

## The six questions

| Question | Meaning |
|---|---|
| Direction ↑ | Chance the price is higher in 1 hour |
| Long bracket | If you buy now, does it hit the profit target, hit the stop-loss, or run out of time first? |
| Short bracket | The same, for betting the price falls |
| Big move | Chance of an unusually large move in the next hour |
| Mean reversion | Chance a stretched price snaps back toward its average |
| Return distribution | Chances for 5 ranges of outcome, from a big fall to a big rise |

## The four models

| Button | Model | In plain words |
|---|---|---|
| LOGIT | Logistic regression | Simple, stable baseline |
| GBM | Gradient boosting | Decision trees that catch non-linear patterns |
| ENS | Ensemble | A blend of the models |
| EVO | Self-improving champion | The current winner of the champion/challenger loop |

All four forecast all the time. The one selected in the top bar is the **primary model**: its forecasts drive the
trading decisions (admin only). Every screen can still show any model.

## Top bar (every screen)

| Item | What it does |
|---|---|
| TESSERA logo | The app name; click to go back to Markets |
| Screen tabs (Markets … Log) | Switch screens. Keys F1 to F12 jump straight to the first twelve. |
| 🔔 Bell | Alert inbox: trades opened and closed, markets gaining or losing validation, drift alarms, model promotions, engine errors. The number is unread alerts. |
| User menu | Who you are signed in as; change password, manage users and invites, audit log (admins), sign out |
| KILL | Kill switch. Blocks every new trade at once; open positions are still managed. Click again (or `unkill`) to release. Admin only. |
| Venue status | Where data comes from and the engine state, e.g. "LIVE · paper · run 1" or "catching up" |
| Price tape | Scrolling prices and 24-hour changes for the watchlist |
| LOGIT · GBM · ENS · EVO | Choose the primary model that drives decisions (admin) |
| Strict / Explore switch | Strict trades only when every gate passes. Explore also trades the preferred side at reduced risk when the strict gates block it, to collect data; it is not edge. |
| Command / | Opens the command line (or press /) |
| Clock | Current time in UTC; every bar and forecast is stamped in UTC |

## The screens

### Markets (F1): the cockpit

| Item | What it does |
|---|---|
| Watchlist | The 12 markets with price and 24-hour change. ◆ = validated (the model may trade it). Click a row to open that market. |
| Market map | The exchange's top perpetuals as boxes: size = 24-hour trading volume, colour = price change |
| Instrument header | Price, 24h change, high, low, turnover, open interest (money in open futures positions) and funding rate (fee between longs and shorts) |
| 1m · 5m · 15m · 1h · 4h | Chart candle length |
| Indicators | EMA 20 and EMA 50 (moving averages) and VWAP (volume-weighted average price) on the chart |
| Brackets | Shows the stop and target the model is pricing for a long and a short |
| Decisions | Marks the model's decisions and trades on the chart (▲ long, ▼ short, with exits) |
| RSI · MACD · Off | The momentum panel under the chart |
| Model signal | The primary model's current view: P(up), chance of a big move, EV long and EV short, and PASS or TRADE with the reason. Calibrated = the probability after calibration; raw = before; base rate = how often it happens normally. |
| EV long / EV short | Expected result in R (1R = the amount risked) after fees and slippage. It must beat the threshold (e.g. 0.10R) to trade. |
| Paper account | Pretend $10,000 account: equity, return, day P&L, realised P&L, open risk, number of trades, win rate |
| Order book | Live resting buy (green) and sell (red) orders, with spread and mid price |
| Decisions tab | Every model decision this bar for every market, with probabilities, EV and the reason |
| Positions tab | Open paper positions: entry, stop, target, unrealised P&L |
| Trades tab | Closed paper trades |
| Time & sales tab | Live trades printing on the exchange |

### Evaluation (F2): is the model any good?

| Item | What it does |
|---|---|
| Question and model pickers | Choose which of the six questions and which model to score |
| Reliability | When the model says 30%, does it happen about 30% of the time? Points on the diagonal = well calibrated. |
| PIT histogram | For the return distribution: flat = honest spreads; a U or a hump = over- or under-confident |
| Walk-forward skill vs base | Day by day, is the model beating simple base rates out of sample? |
| Log-loss reduction | How much better than "climatology" (always guessing the historical rate) the model is; above zero = skill |
| EV ranking | Sorts forecasts into tenths by predicted EV and shows what they actually earned. A rising staircase = the EV is meaningful. |
| Consistency probes | Sanity checks, e.g. a mirrored market should get the mirrored forecast |
| Baselines | Realised R of simple rules (always long, momentum and so on) for comparison |
| Table view | Every question × every model in one table |

### Validation (F3): which markets may it trade?

| Item | What it does |
|---|---|
| Per-symbol bracket skill (90% CI) | Skill on each market with a confidence interval. Only when the whole interval is above zero does the market get its ◆ and become tradable. |
| Page-Hinkley drift | A detector for the model getting worse. Crossing the line raises a drift alarm, which pauses or demotes trading on that market. |
| Skill by hour / session / regime / event | Where the edge lives: Asia vs US hours, trending vs ranging markets, around news events |
| Edge vs cost | Expected edge per market against its trading costs |
| Execution quality | Slippage of real entries compared with the model's assumption |
| Forecast ledger | The SHA-256 hash chain of live forecasts. **Verify the whole chain** re-checks every link; **Download** exports it. Publish the head hash anywhere public and nobody can rewrite history later. |

### Trades (F4): the track record

| Item | What it does |
|---|---|
| Equity curve | The paper account's value over time |
| R multiples | Each trade's result in units of risk |
| Runs | Each settings change starts a new run so results never mix |
| Missed entries | Trades the model wanted but could not take (too much slippage, a risk-gateway rejection and so on) |
| Trade log | Every trade: time, market, side, entry, exit, why it closed, R, P&L |
| Portfolio risk | Correlation of hourly returns, gross and net exposure, BTC beta, and value at risk of the open book |

### Models (F5): self-improvement

| Item | What it does |
|---|---|
| Daily log-loss per model | Lower is better; shows which model is winning each day |
| What the champion uses | Permutation importance: which inputs the champion relies on most |
| Lineage | The family tree of champions and challengers, and when each was promoted and why |

### News (F6): market context

| Item | What it does |
|---|---|
| Fear & Greed index | A crowd-sentiment gauge over 60 days |
| Funding rate history | What longs pay shorts (or the reverse); high positive funding = crowded longs |
| Open interest | Money in open futures positions; rising with price = new money joining the move |
| Long/short account ratio | Share of accounts that are long |
| Headlines | Latest crypto news |
| Liquidations | Forced closures of leveraged traders, live |

### Micro (F7): microstructure, how high-frequency firms see a market

| Item | What it does |
|---|---|
| Coin buttons | Choose BTC, ETH or SOL |
| Feed health | Latency from each exchange to this machine, clock-corrected |
| Consolidated BBO | Best bid and ask on 5 venues side by side (Bybit, Binance perp and spot, OKX, Coinbase) |
| Lead-lag | Which venue moves first, in milliseconds |
| Queue model | Chance the next price move is up given the order-book imbalance |
| Order-flow imbalance, VPIN, Kyle's λ | Pressure from buyers vs sellers, flow "toxicity" (informed traders), and price impact per dollar |
| Trade markouts by size | How the price moves after big vs small trades |
| Book walls | Unusually large resting orders |

### Alpha (F8): very short-term signals

| Item | What it does |
|---|---|
| IC by horizon | How well the 100 ms model predicts returns 0.1 s to 60 s ahead (IC = correlation), with confidence intervals and tradability after fees |
| Expert weights / ensemble coefficients | How the online model blends its experts, updating live |
| Shadow market maker | A GLFT market maker quoting SOL, simulated against the real order book and queue. **Apply & reset** changes its settings (risk aversion and so on) and restarts it. |

### Execution (F9): how to trade without moving the price

| Item | What it does |
|---|---|
| Venue | Connection to Bybit **demo or testnet** only. **Venue keys…** stores practice API keys, **Test connection** checks them, **AUTO-TRADE** sends the model's trades to that practice account (off by default; admin only). |
| Pre-trade risk gateway | The 10 checks every live order must pass. **Save limits** changes them (admin); **Check** dry-runs an example order and shows which checks it would fail and how long each took. Recent decisions are listed. |
| Smart order router | Enter coin, side and dollar size, then **Route**: splits the order across venues' live order books for the lowest total cost including fees |
| Almgren–Chriss | Enter coin, size and horizon, then **Solve**: the optimal schedule for working a large order over time, balancing price impact against risk |
| Native core | The C++ order book against the Python one on the same 300,000 messages: speed per message |

### Lab (F10): test a strategy like a risk committee

| Item | What it does |
|---|---|
| Symbol, Bars, Days | Which market, candle size and how much history |
| Strategy | A strategy family (momentum, mean reversion and so on); every parameter combination counts as a trial. Or **my signal (CSV)**: paste your own timestamp,position lines. |
| Taker fee bp | Trading cost used in the test |
| Run | Runs the backtest with fees, half-spread and funding |
| Equity vs buy & hold | Best configuration against just holding |
| Every trial · Sharpe | All configurations tried; many trials make a lucky winner likely |
| Deflated Sharpe, PSR, MinTRL | Is the best Sharpe still significant after counting how many trials were tried? |
| CSCV / PBO | Probability of backtest overfitting: how often the in-sample winner is below median out of sample |
| Cost sensitivity | How fast the edge dies as costs rise |
| Signal IC decay | How long the signal keeps predicting |
| Walk-forward | Choose settings on the past only, then test on what came next |
| Capacity | How much money the strategy could trade before its own impact eats the edge, from the live book |

### Arena (F11): scoring other forecasts

| Item | What it does |
|---|---|
| Weather | Brier skill of weather services' rain forecasts by lead time, per city, with reliability |
| Prediction markets | How well Manifold crowds' probabilities a week before close matched what happened |

### Options (F12): what the options market expects

| Item | What it does |
|---|---|
| BTC / ETH and expiry picker | Choose the coin and option expiry |
| 30-day ATM implied vs realised | Volatility the market prices against what actually happened; the gap is the variance premium |
| 25Δ risk reversal | Puts vs calls: negative = traders pay up for crash protection |
| Implied move | The ± move the options price in by expiry (one standard deviation) |
| Static arbitrage | Checks quotes for put-call parity, spread and butterfly violations after fees; "none" = clean prices |
| Volatility smile | Implied vol by strike with a fitted SVI curve and the bid-ask range of each quote |
| Market-implied distribution | The probability curve of the price at expiry, read off option prices. **Ask** gives the chance it ends above any price you type. It prices risk; it is not a forecast. |
| Term structure | Implied vol by expiry, and forward vol between expiries |
| Dealer gamma by strike | Estimated hedging pressure from option dealers by strike |
| Desk grid | Implied vol at 10Δ, 25Δ and ATM for each expiry, with risk reversals and butterflies |
| Chain | The raw option quotes |

### Academy, Log and Simulator

| Screen | What it does |
|---|---|
| Academy | 14 short lessons (calibration, walk-forward, microstructure, options and more); **Open** jumps to the screen each one explains |
| Log | Everything the engine did, timestamped: decisions, trades, promotions, errors |
| Simulator (`/hft`) | The original HFT lab: a synthetic exchange, an ITCH 5.0 feed handler and a market-making bot, with latency and adverse-selection experiments |

## Command line

Press **/** (or click Command) and type:

| Command | What it does |
|---|---|
| `ask SOL` | Forecast any perpetual right now, with consistency probes; **Open chart** jumps to it |
| `sym ETH` | Open a market on the Markets screen |
| `eval` · `valid` · `trades` · `models` · `news` | Open those screens |
| `micro BTC` · `alpha ETH` · `exec` · `lab` · `arena` · `options` · `learn` | Open the desk screens |
| `lab momentum SOL 60` | Backtest a strategy family on a market and bar size |
| `primary evo` | Set the primary model (logit, gbm, ens, evo) |
| `explore on` / `explore off` | Explore mode |
| `config` | Strategy settings / start a new run |
| `keys` | Demo/testnet API keys |
| `universe` | Choose which markets are traded |
| `run <label>` | Start a new run with a name |
| `report` | Download a Markdown report |
| `alerts` · `notify` | Alert inbox; push alerts to Telegram, Discord or Slack |
| `ledger` · `risk` | Forecast ledger; portfolio risk |
| `kill` · `unkill` | Kill switch on and off |

## Settings and dialogs

### Strategy configuration (`config`, admin)

Changes apply to the next decision. **Apply** saves; adding a run label starts a new run so results stay separate.

| Setting | What it controls |
|---|---|
| Min EV (R) | Minimum expected profit, in R after costs, needed to trade |
| Direction margin | How far P(up) must be from 50% |
| Trade trigger | Trade on every bar, or only around market events |
| Require big-move favoured | Only trade when a big move is more likely than usual |
| On drift alarm | Pause the market, or fall back to base rates |
| Entry | Taker (cross the spread now) or maker (rest a limit order) |
| IOC cap (bp) | Maximum slippage allowed on entry |
| Break-even after / offset | Move the stop to entry once a trade is this far in profit |
| Charge funding | Include funding payments in P&L |
| Risk per trade | Share of equity risked per trade |
| Explore risk × | Risk multiplier for explore-mode trades |
| Dynamic sizing | Size by confidence and edge |
| Drawdown throttle | Cut size after losses |
| Max positions / Max same side | Limits on open trades in total and in one direction |
| Max open risk / leverage / notional | Portfolio-level caps |
| Daily loss limit | Stop trading for the day after this loss |
| Taker fee / Maker fee / Model slippage | Cost assumptions |
| Page-Hinkley λ | Sensitivity of the drift detector |
| Allowed regimes | Only trade in these market regimes (empty = all) |

### Other dialogs

| Dialog | What it does |
|---|---|
| Venue keys (`keys`) | Paste Bybit **demo or testnet** API keys; **Save**. Keys stay on your machine (`data/.env`) and never reach the browser. |
| Universe (`universe`) | Top 100 perpetuals by volume, with spread and depth. Pick 3 to 30, then **Rebuild with selection** downloads history and retrains. |
| Ask (`ask`) | Instant forecast for any market, with probes; **Open chart** goes to it |
| Alert delivery (`notify`) | Telegram bot or Discord/Slack webhook. **Save**, **Send test**, **Remove destinations**. |
| Push notifications… | In the alert drawer: opens alert delivery |

## Accounts

| Item | What it does |
|---|---|
| Sign in | For servers with accounts |
| Create administrator | First-time setup, only possible on the machine itself |
| Create invite code | Admin makes a one-time code for a new member |
| Create account | Join with an invite code |
| Change password | From the user menu |
| Users | Admin: change roles, disable accounts |
| Audit log | Admin: every state-changing action, who and when |
| Roles | Admin (everything), member (research tools), guest (read-only public view) |

## Safety

| Feature | What it does |
|---|---|
| Paper trading by default | No real money is used unless you deliberately set it up |
| Demo and testnet only | Even when connected, orders can only reach Bybit's practice servers |
| Risk gateway | Ten checks before any order: kill switch, symbol allowlist, size, stale prices, price collar, fat finger, gross exposure, order rate, duplicates, daily loss |
| Kill switch | One click stops all new trades |
| Keys stay local | API keys are stored only in `data/.env` on your machine, never logged, never sent to a browser |

## The other apps

| App | What it does |
|---|---|
| Website | Project overview, video, live prices, the published track record, downloads, and a link to the live terminal |
| Live terminal (browser) | The full terminal above, read-only, hosted from the developer's machine; not always on |
| Desktop app (Mac, Windows) | The full terminal on your computer. First launch downloads 21 days of history and trains (about 10 minutes). |
| Phone app (Android, iPhone, web) | Markets, an options desk and the track record. Read-only: it places no orders. |
| One-line installers | Install the desktop app from Terminal or PowerShell without the "can't be opened" warning |

## Words you will see

| Word | Meaning |
|---|---|
| Perpetual (perp) | A futures contract with no expiry, the most traded crypto product |
| Paper trading | Simulated trades on real prices with pretend money |
| R | One unit of risk: the loss if the stop is hit. +2R = won twice what was risked. |
| EV | Expected value: the average result if this exact bet were repeated many times |
| Calibration | Whether a "70%" happens about 70% of the time |
| Base rate / climatology | How often something happens normally; the bar the model must beat |
| Out of sample | Tested on data the model never saw while learning |
| Walk-forward | Train on the past, test on what came next, step forward, repeat |
| Bootstrap CI | A range for the true skill, from resampling the results |
| Regime | The market's mood: trending, ranging, volatile |
| Drift | The model getting worse because the market changed |
| Funding | Periodic payment between longs and shorts on perpetuals |
| Open interest | Total money in open futures positions |
| Implied volatility | The volatility priced into options |
| Delta (Δ) | Option sensitivity to price; 25Δ ≈ a 25% chance of ending in the money |
| Slippage | Paying worse than the quoted price when your order fills |
| Hash chain | Records linked by fingerprints, so any change breaks the chain |

---

[Website](https://alijaipuri.github.io/tessera/) · [README](README.md) · [Download](README.md#download)
