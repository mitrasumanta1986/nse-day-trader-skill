#!/usr/bin/env python3
"""Fast index and commodity snapshot for the live feed.

Nine instruments: NIFTY 50, BANK NIFTY, SENSEX, NIFTY MIDCAP 50, NIFTY SMALLCAP,
India VIX, gold, silver and Brent crude.

Fetches Yahoo directly rather than through the pack's ``nsemkt`` helper, because
that helper appends a ``.NS`` suffix meant for NSE equities, which breaks index
and commodity symbols like ``^BSESN`` and ``GC=F``.

Runs in a couple of seconds so it can sit on a 5-minute schedule.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import urllib.parse
import urllib.request

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# label, yahoo symbol, unit
INSTRUMENTS = [
    ("NIFTY 50", "^NSEI", ""),
    ("BANK NIFTY", "^NSEBANK", ""),
    ("SENSEX", "^BSESN", ""),
    ("NIFTY MIDCAP 50", "^NSEMDCP50", ""),
    # ^CNXSC has a data gap on Yahoo, so the smallcap line uses the Nifty
    # Smallcap 250 ETF as a proxy. Labelled as such on the dashboard.
    ("SMALLCAP 250 (ETF)", "HDFCSML250.NS", ""),
    ("INDIA VIX", "^INDIAVIX", ""),
    ("USD / INR", "INR=X", "Rs "),
    ("BRENT CRUDE", "BZ=F", "$"),
]

# Used only to derive rupee metal rates; not shown directly.
METAL_FEEDS = {"gold": "GC=F", "silver": "SI=F"}
OUNCE_GRAMS = 31.1035


def yahoo(symbol: str, interval: str, range_: str) -> list[tuple[int, float]]:
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(symbol)}?range={range_}&interval={interval}")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.load(resp)
    result = (data.get("chart") or {}).get("result") or []
    if not result:
        return []
    res = result[0]
    stamps = res.get("timestamp") or []
    closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    return [(t, c) for t, c in zip(stamps, closes) if c is not None]


def session_state(now: dt.datetime) -> str:
    if now.weekday() >= 5:
        return "WEEKEND"
    t = now.time()
    if t < dt.time(9, 15):
        return "PRE_OPEN"
    if t > dt.time(15, 30):
        return "POST_CLOSE"
    return "OPEN"


def quote_for(label: str, symbol: str, unit: str) -> dict:
    daily = yahoo(symbol, "1d", "1mo")
    if len(daily) < 2:
        raise ValueError("not enough daily bars")
    prev_close = daily[-2][1]
    price, bar_ts, intraday = daily[-1][1], daily[-1][0], False

    try:
        intra = yahoo(symbol, "5m", "1d")
        if intra:
            price, bar_ts, intraday = intra[-1][1], intra[-1][0], True
    except Exception:
        pass

    chg = (price / prev_close - 1) * 100 if prev_close else None
    return {
        "label": label,
        "symbol": symbol,
        "unit": unit,
        "close": round(price, 2),
        "prev_close": round(prev_close, 2),
        "change_pct": round(chg, 2) if chg is not None else None,
        "bar_time": dt.datetime.fromtimestamp(bar_ts, IST).isoformat(timespec="minutes") if bar_ts else None,
        "intraday": intraday,
    }


def main() -> None:
    now = dt.datetime.now(IST)
    rows, errors = [], []

    for label, symbol, unit in INSTRUMENTS:
        try:
            rows.append(quote_for(label, symbol, unit))
        except Exception as exc:
            errors.append(f"{label} ({symbol}): {exc}")

    # MCX blocks scripted access (HTTP 403) and no free feed mirrors its
    # contracts, so rupee metal rates are derived: COMEX $/oz x USD/INR,
    # converted to the MCX quoting units (gold per 10 g, silver per kg).
    # Actual MCX prints sit above this by the import duty and GST margin.
    usd_px = {q["label"]: q["close"] for q in rows}
    usdinr = usd_px.get("USD / INR")
    if usdinr:
        for metal, symbol in METAL_FEEDS.items():
            try:
                bars = yahoo(symbol, "1d", "1mo")
                if len(bars) < 2:
                    continue
                usd = bars[-1][1]
                chg = (usd / bars[-2][1] - 1) * 100 if bars[-2][1] else None
                if metal == "gold":
                    rows.append({
                        "label": "GOLD (MCX-implied)", "symbol": symbol, "unit": "Rs ",
                        "close": round(usd * usdinr * 10 / OUNCE_GRAMS),
                        "change_pct": round(chg, 2) if chg is not None else None,
                        "note": "per 10 g - implied, MCX prints higher by duty+GST",
                    })
                else:
                    rows.append({
                        "label": "SILVER (MCX-implied)", "symbol": symbol, "unit": "Rs ",
                        "close": round(usd * usdinr * 1000 / OUNCE_GRAMS),
                        "change_pct": round(chg, 2) if chg is not None else None,
                        "note": "per kg - implied, MCX prints higher by duty+GST",
                    })
            except Exception as exc:
                errors.append(f"{metal}: {exc}")

    payload = {
        "generated_ist": now.isoformat(timespec="seconds"),
        "session": session_state(now),
        "quotes": rows,
        "errors": errors,
    }

    out_dir = os.path.join("reports", "live")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "live.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)

    for r in rows:
        print(f"  {r['label']:<17} {r['unit']}{r['close']:>12,.2f}  "
              f"{(r['change_pct'] if r['change_pct'] is not None else 0):+.2f}%"
              f"{'' if r.get('intraday') else '  (close)'}")
    print(f"  session {payload['session']}  ->  {path}  ({len(rows)} quotes)")
    for e in errors:
        print(f"  warning: {e}")


if __name__ == "__main__":
    main()
