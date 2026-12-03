# NSE Day Trader - Skill Pack + Dashboard

A broker-neutral **Indian market (NSE)** day-trading toolkit for AI coding agents, plus a live
dashboard covering market context, institutional flows, index options and F&O stock setups.

Everything here **analyses and plans**. Nothing places an order, connects to a broker, or gives
buy/sell advice. NSE data can be delayed — confirm prices with your broker.

---

## Live dashboard

**https://mitrasumanta1986.github.io/nse-day-trader-skill/**

Published by GitHub Actions and refreshed automatically on NSE trading days. One workflow
(`live.yml`) rebuilds every panel and redeploys the site, and each run queues the next one.

Pages: dashboard (`index.html`) · news (`news.html`)

The live index snapshot (`reports/live/live.json`) is rebuilt every 5 minutes and deployed with
the site, so the dashboard reads it from the same origin — no side branch, no CDN fallback.

| Panel | Refresh |
|---|---|
| Live indices | every 5 minutes |
| Index options, F&O long/short, watchlist news, market overview, FII/DII, analysis note | every third run (about 15 minutes) |
| Nifty 100 scan (watchlist) | every sixth run (about 30 minutes), plus once after 16:15 IST for the closing setups |

The slower panels are keyed off the run count rather than the clock because the self-queued
runs drift off the cron grid. Each deploy keeps whichever copy of a report is newer, so a run
that skips the heavy scan never publishes yesterday's panel over a fresh one.

---

## Scheduling (why it may look stale)

GitHub's `schedule:` trigger is best-effort. Under load it delays runs and **silently drops**
them — a dropped run leaves no failed entry in the Actions tab. In this repository it has never
fired, so `live.yml` no longer depends on it: the `keepalive` job at the end of every run queues
the next run itself (every 5 minutes in market hours, every 5 hours otherwise).

Check whether the chain is alive:

```bash
gh run list --limit 5
gh run list --event schedule --limit 5   # expected to be empty here
```

To stop the loop, delete `.github/live-loop` and push, or set the `LIVE_LOOP` repository
variable to `off`. Any run already queued then exits without queueing another.

One queue at a time matters: the workflow uses the `pages` concurrency group, so a second
queued run replaces the pending one rather than stacking up deploys.

If the chain ever stops, start it again from the Actions tab (**Live feed (5 min)** →
*Run workflow*) or with `tools/dispatch_workflow.sh live.yml`.

---

## Quick start (local)

**Windows**

| Double-click | What it does |
|---|---|
| `START-NSE-Trader.bat` | Menu: market overview, scanner, FII/DII, options, F&O long/short, news, open reports |
| `OPEN-DASHBOARD.bat` | Serves the dashboard locally and opens it in your browser |

Requires **Python 3.9+** on PATH (`python --version`).

**Any machine / agent**: the skills live in `.agents/skills/`. Point your agent at that folder, then
ask in plain language — e.g. *"analyse the Indian market today"*, *"scan Nifty 100 for setups"*,
*"where should my stop be on this trade"*.

---

## What the dashboard shows

- **Market health** — 0–100 score with per-component breakdown, session type and data confidence
- **Indices** — NIFTY 50, BANK NIFTY, India VIX with trend and moving-average position
- **Breadth** — advances/declines, % above 20DMA and 50DMA, coverage
- **Sector rotation** — up/down sector count, average move, leaders
- **Watchlist** — latest Nifty 100 scan: setup, score, RSI, volume ratio, pivot and stop hint
- **Index options** — max pain, largest call/put OI walls, PCR, top OI strikes (NIFTY, BANKNIFTY)
- **FII / DII** — cash net flows plus F&O open interest: index futures net and long %, index options,
  stock futures, for FII and DII
- **F&O stocks** — long *and* short setups across the F&O universe, never the same stock on both sides

`news.html` lists official NSE filings and public headlines for the current watchlist, filterable by
ticker, tag or text.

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

## Extra tools in `tools/`

The pack covers cash-market flows only, so these extend it. All read official NSE data, need no
API key, and write JSON + Markdown into `reports/`.

| Script | What it produces |
|---|---|
| `fii_all.py` | FII/DII **cash** net flows plus **F&O** participant-wise open interest and traded volume (index/stock futures and options) |
| `option_chain.py` | Index option chain rebuilt from the daily F&O bhavcopy: **max pain**, largest call/put OI strikes, PCR, top OI strikes |
| `fno_scanner.py` | Long **and** short daily setups across the current F&O universe, using the same indicator logic as the Nifty 100 scanner, mirrored for shorts |
| `watchlist_tickers.py` | Prints the news ticker list derived from the latest scan/F&O output |

```bash
python tools/fii_all.py          # -> reports/fii
python tools/option_chain.py     # -> reports/options
python tools/fno_scanner.py      # -> reports/fno
```

Notes on sources: `fii_all.py` and `option_chain.py` use NSE's archives (participant-wise files and
the F&O bhavcopy) because NSE's live option-chain API blocks scripted access. F&O figures are
**contract counts**, not rupee values, and open interest shows positions rather than direction — a
large short book can be a hedge. Max pain is a mechanical calculation, not a forecast.

---

## Requirements

Python 3.9+ and the standard library only. Scripts fetch public NSE/Yahoo data over HTTPS, so an
internet connection is required. No API keys, no accounts, no broker credentials.

---

## Disclaimer

Educational and analytical tooling only. Not investment advice. Day trading NSE equities and F&O
carries a high risk of loss. Data may be delayed or incomplete. Verify every number before acting,
and never risk money you cannot afford to lose.
