# NSE Day Trader - Skill Pack + Dashboard

A broker-neutral **Indian market (NSE)** day-trading toolkit for AI coding agents, plus a local
dashboard for market context, position sizing and trade journalling.

Everything here **analyses and plans**. Nothing places an order, connects to a broker, or gives
buy/sell advice. NSE data can be delayed — confirm prices with your broker.

---

## Quick start

**Windows**

| Double-click | What it does |
|---|---|
| `START-NSE-Trader.bat` | Menu: market overview, stock scanner, open reports |
| `OPEN-DASHBOARD.bat` | Starts a local server and opens the dashboard in your browser |

Requires **Python 3.9+** on PATH (`python --version`).

**Any machine / agent**: the skills live in `.agents/skills/`. Point your agent at that folder, then
ask in plain language — e.g. *"analyse the Indian market today"*, *"scan Nifty 100 for setups"*,
*"where should my stop be on this trade"*.

---

## The 13 skills

| Skill | Purpose |
|---|---|
| `nse-trader` | Router — picks the right skill for your request |
| `nse-trader-market` | NIFTY 50, BANK NIFTY, India VIX, breadth, sector rotation, FII/DII → 0–100 market-health score |
| `nse-trader-scanner` | 20D breakouts, bull flags, 20DMA reclaims, oversold bounces, 52W-high proximity, opening-range breaks |
| `nse-trader-news` | NSE corporate announcements + Indian news headlines, tagged and de-duplicated |
| `nse-trader-flows` | FII/DII cash activity, bulk & block deals, delivery percentages |
| `nse-trader-analyst` | Company results / earnings review |
| `nse-trader-entry` | 09:15 opening-range breakout timer on 5-minute bars |
| `nse-trader-exit` | Stop and target planning before entry (ORB midpoint, ATR, tick rounding, MIS flat-by) |
| `nse-trader-timemachine` | Replays a plan + 10,000 bootstrap simulations for target-first vs stop-first odds |
| `nse-trader-budget` | Position sizing with brokerage, STT, stamp duty, exchange charges and GST |
| `nse-trader-risk` | Hard gate — PASS/BLOCK against your loss caps, trade count, entry window, duplicates |
| `nse-trader-broker` | Manual order ticket as portable JSON/Markdown, only after a risk PASS |
| `nse-trader-alerts` | Watches stop, target, open and flat-by time |

### Intended workflow

```text
market → scanner → news → entry → exit → timemachine → budget → risk
        → manual broker ticket → alerts
```

`nse-trader-exit`, `nse-trader-budget` and `nse-trader-risk` are not optional. A BLOCK verdict ends
the workflow — it is not meant to be worked around.

---

## The dashboard

`dashboard.html` reads the JSON the skills write and shows:

- market-health score with a component breakdown
- NIFTY 50 / BANK NIFTY / India VIX, breadth, sector rotation, FII & DII cash flow
- the latest scan watchlist with setups, score, pivot and stop hints
- **position size calculator** — sizes from your stop, not from conviction
- **expectancy calculator** — is your win rate × R actually positive?
- **pre-trade checklist** — the same gate the skills enforce, as a habit
- **trade journal** — logs R multiples, win rate, profit factor; exports CSV

Reports are written to `reports/` and are not committed (see `.gitignore`).

Run the market report once first, otherwise the dashboard shows a "no data yet" banner.

---

## Requirements

Python 3.9+ and the standard library only. Scripts fetch public NSE/Yahoo data over HTTPS, so an
internet connection is required. No API keys, no accounts, no broker credentials.

---

## Disclaimer

Educational and analytical tooling only. Not investment advice. Day trading NSE equities and F&O
carries a high risk of loss. Data may be delayed or incomplete. Verify every number before acting,
and never risk money you cannot afford to lose.
