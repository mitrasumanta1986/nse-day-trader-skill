#!/usr/bin/env python3
"""Fast NIFTY / BANKNIFTY / India VIX snapshot for the live feed.

Deliberately tiny: three quotes, no breadth scan, no sector sweep. Runs in a few
seconds so it can go on a 5-minute schedule without holding a runner.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MARKET = os.path.join(ROOT, ".agents", "skills", "nse-trader-market", "scripts")
if MARKET not in sys.path:
    sys.path.insert(0, MARKET)

import nsemkt  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SYMBOLS = [("NIFTY 50", "^NSEI"), ("BANK NIFTY", "^NSEBANK"), ("INDIA VIX", "^INDIAVIX")]


def session_state(now: dt.datetime) -> str:
    if now.weekday() >= 5:
        return "WEEKEND"
    t = now.time()
    if t < dt.time(9, 15):
        return "PRE_OPEN"
    if t > dt.time(15, 30):
        return "POST_CLOSE"
    return "OPEN"


def main() -> None:
    now = dt.datetime.now(IST)
    rows = []
    errors = []

    for label, symbol in SYMBOLS:
        try:
            daily = nsemkt.yahoo_chart(symbol, "1d", "5d").get("bars") or []
            if len(daily) < 2:
                raise ValueError("not enough daily bars")
            prev_close = daily[-2]["c"]
            fallback = daily[-1]["c"]

            # Intraday 5-minute bars give the current price while the market is
            # open; outside hours the last daily close is the honest number.
            price, bar_time, intraday = fallback, str(daily[-1].get("t")), False
            try:
                intra = nsemkt.yahoo_chart(symbol, "5m", "1d").get("bars") or []
                if intra:
                    price, bar_time, intraday = intra[-1]["c"], str(intra[-1].get("t")), True
            except Exception:
                pass

            chg = (price / prev_close - 1) * 100 if prev_close else None
            rows.append({
                "label": label,
                "symbol": symbol,
                "close": round(price, 2),
                "prev_close": round(prev_close, 2),
                "change_pct": round(chg, 2) if chg is not None else None,
                "bar_time": bar_time,
                "intraday": intraday,
            })
        except Exception as exc:
            errors.append(f"{symbol}: {exc}")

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
        print(f"  {r['label']:<11} {r['close']:>10,.2f}  {r['change_pct']:+.2f}%")
    print(f"  session {payload['session']}  ->  {path}")
    for e in errors:
        print(f"  warning: {e}")


if __name__ == "__main__":
    main()
