#!/usr/bin/env python3
"""Five short, factual lines about the current NIFTY and BANK NIFTY charts.

Rule-based, not predictive: it reads the same data the dashboard shows (index
levels and moving averages, India VIX, breadth from the market report, and the
nearest option levels) and writes plain sentences.

Output: reports/analysis/note.json
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import live_snapshot as L  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def load_json(rel: str):
    try:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def trend_words(close: float, sma20: float | None, sma50: float | None) -> str:
    if not sma20 or not sma50:
        return "trend unclear"
    if close > sma20 > sma50:
        return "in an uptrend"
    if close < sma20 < sma50:
        return "in a downtrend"
    if close > sma20:
        return "holding above its 20-day average but below the 50-day"
    if close < sma20:
        return "below its 20-day average, inside a weaker trend"
    return "flat around its averages"


def index_line(name: str, symbol: str) -> tuple[str, dict]:
    daily = L.yahoo(symbol, "1d", "6mo")
    if len(daily) < 60:
        return f"{name}: data unavailable right now.", {}
    closes = [c for _, c in daily]
    close = closes[-1]
    prev = closes[-2]
    chg = (close / prev - 1) * 100 if prev else 0.0
    sma20 = sum(closes[-20:]) / 20
    sma50 = sum(closes[-50:]) / 50
    hi5, lo5 = max(closes[-5:]), min(closes[-5:])

    line = (f"{name} at {close:,.0f} ({chg:+.2f}% today), {trend_words(close, sma20, sma50)}; "
            f"5-day range {lo5:,.0f}-{hi5:,.0f}.")
    return line, {"close": close, "chg": chg, "sma20": sma20, "sma50": sma50}


def main() -> None:
    now = dt.datetime.now(IST)
    lines: list[str] = []

    nifty_line, _ = index_line("NIFTY", "^NSEI")
    bank_line, _ = index_line("BANK NIFTY", "^NSEBANK")
    lines += [nifty_line, bank_line]

    # Volatility
    try:
        vix = L.yahoo("^INDIAVIX", "1d", "3mo")
        vc = [c for _, c in vix]
        v_now, v_prev = vc[-1], vc[-2]
        v_chg = (v_now / v_prev - 1) * 100 if v_prev else 0
        v_sma = sum(vc[-20:]) / 20
        mood = ("calm" if v_now < 14 else "moderate" if v_now < 20 else "elevated")
        lines.append(f"India VIX {v_now:.2f} ({v_chg:+.2f}%), {mood} volatility, "
                     f"{'above' if v_now > v_sma else 'below'} its 20-day average.")
    except Exception:
        lines.append("India VIX unavailable.")

    # Breadth from the last market report
    market = load_json(os.path.join("reports", "market", "market.json"))
    b = (market or {}).get("breadth") or {}
    if b:
        advancing = b.get("advancers", 0)
        declining = b.get("decliners", 0)
        above20 = b.get("above_sma20_pct")
        tone = "broad participation" if (above20 or 0) >= 60 else "narrow participation"
        lines.append(f"{advancing} advancing vs {declining} declining in the scanned universe, "
                     f"{above20:.0f}% above their 20-day average - {tone}.")
    else:
        lines.append("Breadth data unavailable.")

    # Nearest option levels
    opts = load_json(os.path.join("reports", "options", "options.json"))
    if opts and opts.get("indices"):
        bits = []
        for idx in opts["indices"][:2]:
            r = (idx.get("resistance") or [{}])[0]
            s = (idx.get("support") or [{}])[0]
            if r.get("strike") and s.get("strike"):
                bits.append(f"{idx['symbol']} {s['strike']:,.0f} / {r['strike']:,.0f}")
        if bits:
            lines.append("Nearest option support / resistance: " + "; ".join(bits) + ".")

    lines = lines[:5]
    payload = {
        "generated_ist": now.isoformat(timespec="seconds"),
        "lines": lines,
        "source_note": "Rule-based read of index charts, VIX, breadth and option OI. Not a forecast.",
    }

    out_dir = os.path.join("reports", "analysis")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "note.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)

    for i, line in enumerate(lines, 1):
        print(f"  {i}. {line}")
    print(f"  -> {path}")


if __name__ == "__main__":
    main()
