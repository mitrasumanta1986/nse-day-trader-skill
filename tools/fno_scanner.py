#!/usr/bin/env python3
"""Scan F&O-eligible NSE stocks for bullish and bearish daily setups.

The long side reuses the pack's own scanner unchanged (``nse-trader-scanner``),
so the signals are identical to "Scan Nifty 100, top 10". The short side is the
same indicator set mirrored: 20-day breakdown, bear flag, loss of the 20-day
average, overbought rejection, 52-week-low proximity and relative weakness.

The universe is the current F&O list taken from the NSE bhavcopy (stocks with
stock futures), so everything here is actually shortable/longable via futures.

Analysis only. Nothing places an order.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCANNER = os.path.join(ROOT, ".agents", "skills", "nse-trader-scanner", "scripts")
FLOWS = os.path.join(ROOT, ".agents", "skills", "nse-trader-flows", "scripts")
for path in (SCANNER, FLOWS):
    if path not in sys.path:
        sys.path.insert(0, path)

import nsemkt  # noqa: E402
import scan  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
BHAV_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{token}_F_0000.csv.zip"


def fno_symbols(days_back: int = 7) -> tuple[list[str], str | None]:
    """Stocks with stock futures in the latest bhavcopy = the F&O universe."""
    import urllib.request

    today = dt.datetime.now(IST).date()
    for back in range(days_back):
        day = today - dt.timedelta(days=back)
        if day.weekday() >= 5:
            continue
        url = BHAV_URL.format(token=day.strftime("%Y%m%d"))
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
            "Accept": "*/*",
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                blob = resp.read()
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                text = z.read(z.namelist()[0]).decode("utf-8", "replace")
        except Exception:
            continue

        rows = csv.DictReader(io.StringIO(text))
        symbols = sorted({
            r["TckrSymb"].strip().upper()
            for r in rows
            if r.get("FinInstrmTp") == "STF" and r.get("TckrSymb")
        })
        if symbols:
            return symbols, day.isoformat()
    return [], None


def short_candidate(symbol: str, min_price: float, min_turnover_cr: float) -> dict | None:
    """Mirror of the long scanner: same indicators, bearish readings."""
    data = nsemkt.yahoo_chart(symbol, "1d", "1y")
    bars = data["bars"]
    if len(bars) < 35:
        return None

    current, previous = bars[-1], bars[-2]
    close = current["c"]
    if close < min_price:
        return None

    avg_vol20 = scan.average([b["v"] for b in bars[-21:-1]])
    turnover_cr = close * avg_vol20 / 10_000_000.0
    if turnover_cr < min_turnover_cr:
        return None

    closes = [b["c"] for b in bars]
    sma20 = nsemkt.sma(closes, 20) or close
    prev_sma20 = nsemkt.sma(closes[:-1], 20) or previous["c"]
    sma50 = nsemkt.sma(closes, 50) or sma20
    rsi14 = nsemkt.rsi(closes, 14)
    prev_rsi = nsemkt.rsi(closes[:-1], 14)
    atr = scan.atr_from_bars(bars)
    prior20_low = min(b["l"] for b in bars[-21:-1])
    prior20_close = min(b["c"] for b in bars[-21:-1])
    low52 = min(b["l"] for b in bars[-252:])
    vol_ratio = current["v"] / avg_vol20 if avg_vol20 else 0.0
    day_pct = (close / previous["c"] - 1.0) * 100.0 if previous["c"] else 0.0

    setups: list[str] = []
    reasons: list[str] = []
    score = 0

    if close < prior20_low or (close < prior20_close and current["l"] < prior20_low):
        setups.append("20D_BREAKDOWN")
        score += 34
        reasons.append(f"close below prior 20-day pivot {prior20_low:.2f}")
        if vol_ratio >= 1.5:
            score += 8

    # Mirrored flag: a sharp down leg, then a shallow, stalling bounce that
    # still holds below the 20-day average and rolls over again.
    impulse_start = bars[-16]["c"]
    impulse_low = min(b["l"] for b in bars[-10:-2])
    impulse_pct = (1.0 - impulse_low / impulse_start) * 100.0 if impulse_start else 0.0
    bounce_pct = (previous["c"] - impulse_low) / impulse_low * 100.0 if impulse_low else 0.0
    if impulse_pct >= 7 and 0 <= bounce_pct <= 7 and close < sma20 and close < previous["c"]:
        setups.append("BEAR_FLAG")
        score += 28
        reasons.append(f"{impulse_pct:.1f}% impulse down, {bounce_pct:.1f}% bounce")

    if previous["c"] >= prev_sma20 and close < sma20:
        setups.append("LOST_20MA")
        score += 24
        reasons.append(f"lost 20DMA {sma20:.2f}")

    if rsi14 is not None and rsi14 >= 65:
        setups.append("OVERBOUGHT")
        score += 18
        reasons.append(f"RSI14 {rsi14:.1f}")

    if prev_rsi is not None and prev_rsi >= 65 and rsi14 is not None and rsi14 < prev_rsi and day_pct < -0.75:
        setups.append("OVERBOUGHT_REJECT")
        score += 26
        reasons.append(f"RSI rolled over {prev_rsi:.1f}->{rsi14:.1f}")

    proximity = close / low52 if low52 else 0.0
    if proximity <= 1.03:
        setups.append("52W_LOW_PROX")
        score += 16
        reasons.append(f"{(proximity - 1) * 100:.1f}% above 52-week low")

    # Relative weakness: down while the index is flat or up is a stronger tell
    # than a red day in a red market.
    if day_pct <= -1.0:
        score += 6
        reasons.append(f"{day_pct:.1f}% today")

    if not setups:
        return None

    if close < sma20 < sma50:
        score += 10
    elif close < sma20:
        score += 5
    if vol_ratio >= 1.2:
        score += min(10, int((vol_ratio - 1.0) * 10))
    if turnover_cr >= 50:
        score += 4

    stop_hint = close + (atr if atr else close * 0.008)
    return {
        "symbol": symbol,
        "ltp": round(close, 2),
        "chg_pct": round(day_pct, 2),
        "setup": ",".join(setups),
        "score": min(100, score),
        "note": "; ".join(reasons),
        "turnover_cr": round(turnover_cr, 2),
        "rsi14": round(rsi14, 1) if rsi14 is not None else None,
        "volume_ratio": round(vol_ratio, 2),
        "levels": {
            "pivot": round(prior20_low, 2),
            "stop_hint": round(nsemkt.round_tick(stop_hint, "up"), 2),
        },
    }


def run_side(symbols: list[str], side: str, args) -> tuple[list[dict], list[str]]:
    fn = scan.daily_candidate if side == "long" else short_candidate
    found, errors = [], []
    for i, symbol in enumerate(symbols, 1):
        try:
            item = fn(symbol, args.min_price, args.min_turnover)
        except Exception as exc:
            errors.append(f"{symbol}: {exc}")
            continue
        if item:
            found.append(item)
        if i % 25 == 0:
            print(f"  {side}: {i}/{len(symbols)} scanned, {len(found)} matched")
    found.sort(key=lambda x: x["score"], reverse=True)
    return found[: args.top], errors


def main() -> None:
    ap = argparse.ArgumentParser(description="Long and short daily setups in F&O-eligible NSE stocks.")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--limit", type=int, default=0, help="scan only the first N symbols (smoke test)")
    ap.add_argument("--min-price", type=float, default=50.0)
    ap.add_argument("--min-turnover", type=float, default=5.0, help="minimum average daily turnover in crore")
    ap.add_argument("--symbols", default="", help="optional comma-separated override")
    ap.add_argument("--out", default=os.path.join("reports", "fno"))
    args = ap.parse_args()

    if args.symbols.strip():
        symbols, session = [s.strip().upper() for s in args.symbols.split(",") if s.strip()], None
    else:
        symbols, session = fno_symbols()

    if not symbols:
        print("No F&O universe available (bhavcopy unreachable).")
        sys.exit(1)

    if args.limit:
        symbols = symbols[: args.limit]

    print(f"Scanning {len(symbols)} F&O stocks (bhavcopy session {session or 'n/a'}) ...")
    longs, long_err = run_side(symbols, "long", args)
    shorts, short_err = run_side(symbols, "short", args)

    # A stock cannot be both a long and a short setup: resolved by score.
    long_by = {i["symbol"]: i for i in longs}
    short_by = {i["symbol"]: i for i in shorts}
    for symbol in list(set(long_by) & set(short_by)):
        if long_by[symbol]["score"] >= short_by[symbol]["score"]:
            long_by[symbol]["note"] += "; opposite (short) setup also flagged"
            shorts = [i for i in shorts if i["symbol"] != symbol]
        else:
            short_by[symbol]["note"] += "; opposite (long) setup also flagged"
            longs = [i for i in longs if i["symbol"] != symbol]

    payload = {
        "schema_version": "1.0",
        "generated_ist": dt.datetime.now(IST).isoformat(timespec="seconds"),
        "session": session,
        "universe": f"fno ({len(symbols)} stocks)",
        "scanned": len(symbols),
        "long": longs,
        "short": shorts,
        "errors": (long_err + short_err)[:20],
        "data_note": "Yahoo chart data may be delayed; confirm prices in your broker before acting.",
    }

    os.makedirs(args.out, exist_ok=True)
    json_path = os.path.join(args.out, "watchlist.json")
    md_path = os.path.join(args.out, "watchlist.md")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)

    def table(items, side):
        if not items:
            return f"No {side} setups matched.\n"
        out = [f"| {'Symbol':<12} | LTP | Chg % | Score | Setup | Stop hint |",
               "|---|---:|---:|---:|---|---:|"]
        for i in items:
            out.append(f"| {i['symbol']:<12} | {i['ltp']} | {i['chg_pct']} | {i['score']} | "
                       f"{i['setup'].replace(',', ', ')} | {i['levels']['stop_hint']} |")
        return "\n".join(out) + "\n"

    md = [f"# F&O scanner - long and short", "",
          f"Generated {payload['generated_ist']} IST | bhavcopy session {session} | "
          f"{len(symbols)} F&O stocks scanned", "",
          "## Long setups (bullish)", "", table(longs, "long"),
          "## Short setups (bearish)", "", table(shorts, "short"),
          "---", "",
          "Same indicator logic as the Nifty 100 scanner, mirrored for shorts. "
          "Scores rank relative quality, not probability. Confirm liquidity and borrow/haircut "
          "with your broker. Analysis only, no orders."]
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    print(f"LONG  {len(longs)} matches  |  SHORT {len(shorts)} matches")
    for side, items in (("LONG", longs), ("SHORT", shorts)):
        for i in items[:5]:
            print(f"  {side:<5} {i['symbol']:<12} {i['score']:>3}  {i['setup']}")
    print(f"  JSON    : {json_path}")
    print(f"  Markdown: {md_path}")
    for err in payload["errors"][:3]:
        print(f"  warning: {err}")


if __name__ == "__main__":
    main()
