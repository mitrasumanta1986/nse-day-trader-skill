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

    ("INDIA VIX", "^INDIAVIX", ""),
    ("USD / INR", "INR=X", "Rs "),
    ("BRENT CRUDE", "BZ=F", "$"),
]

# Moneycontrol publishes the MCX front-month quotes; MCX itself blocks scripts.
MCX_URL = ("https://priceapi.moneycontrol.com/technicalCompanyData/commodity/"
           "getMajorCommodities?deviceType=W&tabName=MCX")
# MCX quote symbol -> (dashboard label, unit note)
MCX_WANTED = {
    "GOLD": ("GOLD (MCX)", "per 10 g"),
    "SILVER": ("SILVER (MCX)", "per kg"),
}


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


def nse_index_smallcap() -> dict | None:
    """Official NIFTY Smallcap 100 close from NSE's daily index file.

    NSE does not publish a Smallcap 50 index, and Yahoo's smallcap symbol only
    returns a single bar, so this uses NSE's own end-of-day index snapshot.
    """
    today = dt.datetime.now(IST).date()
    for back in range(6):
        day = today - dt.timedelta(days=back)
        if day.weekday() >= 5:
            continue
        url = ("https://nsearchives.nseindia.com/content/indices/"
               f"ind_close_all_{day.strftime('%d%m%Y')}.csv")
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                text = resp.read().decode("utf-8", "replace")
        except Exception:
            continue

        for line in text.splitlines():
            cells = line.split(",")
            if len(cells) < 8:
                continue
            if cells[0].strip().upper() != "NIFTY SMALLCAP 100":
                continue
            try:
                return {
                    "label": "SMALLCAP 100",
                    "symbol": "NSE:NIFTYSMLCAP100",
                    "unit": "",
                    "close": float(cells[5]),
                    "change_pct": float(cells[7]),
                    "note": f"NSE official, {cells[1].strip()} close",
                }
            except (ValueError, IndexError):
                continue
    return None


def mcx_quotes() -> tuple[list[dict], list[str]]:
    """Front-month MCX gold and silver in rupees, via Moneycontrol's feed."""
    req = urllib.request.Request(MCX_URL, headers={
        "User-Agent": UA,
        "Accept": "application/json",
        "Referer": "https://www.moneycontrol.com/",
    })
    with urllib.request.urlopen(req, timeout=25) as resp:
        payload = json.load(resp)

    data = payload.get("data") or {}
    rows, errors = [], []
    for item in data.get("list") or []:
        symbol = (item.get("symbol") or "").upper()
        if symbol not in MCX_WANTED:
            continue
        label, unit_note = MCX_WANTED[symbol]
        try:
            price = float(item["lastPrice"])
            chg = float(item.get("priceChangePercentage") or 0)
        except (KeyError, TypeError, ValueError):
            errors.append(f"MCX {symbol}: unparseable quote")
            continue
        rows.append({
            "label": label,
            "symbol": f"MCX:{symbol}",
            "unit": "Rs ",
            "close": round(price, 2),
            "change_pct": round(chg, 2),
            "note": f"{unit_note} - {item.get('expDate','')} contract".strip(),
        })
    return rows, errors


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

    try:
        small = nse_index_smallcap()
        if small:
            rows.append(small)
        else:
            errors.append("smallcap: NSE index file unavailable")
    except Exception as exc:
        errors.append(f"smallcap: {exc}")

    # Real MCX front-month contracts, from Moneycontrol.
    try:
        mcx_rows, mcx_errors = mcx_quotes()
        rows.extend(mcx_rows)
        errors.extend(mcx_errors)
        if not mcx_rows:
            errors.append("MCX: no gold/silver rows in the Moneycontrol feed")
    except Exception as exc:
        errors.append(f"MCX: {exc}")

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
