---
title: Tessera
emoji: 📈
colorFrom: gray
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Live quant research terminal (paper trading, read-only demo)
---

# Tessera: public web demo

The full Tessera terminal, running live in your browser: self-improving forecast models on 12 markets,
a paper-trading forward test, an options desk, a pre-trade risk gateway and more.

* **Read-only.** Visitors can look at everything and change nothing. No accounts, no keys, no real money.
* **Paper trading only.** Nothing here can place an order on any exchange.
* **Market data: OKX public API.** The desktop app uses Bybit; Bybit blocks US servers, where Spaces run.
  This demo's track record therefore starts fresh and is separate from the published Bybit one.
* **First visit after a restart:** the Space downloads 21 days of history and trains its models, which
  takes a few minutes. A free Space also sleeps after 48 hours without visitors.

Source code, desktop and phone apps: https://github.com/alijaipuri/tessera
