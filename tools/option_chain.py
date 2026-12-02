#!/usr/bin/env python3
"""Index option analytics for NIFTY and BANKNIFTY from the official NSE bhavcopy.

NSE's option-chain API blocks scripted access, so this reads the daily F&O
bhavcopy archive instead and rebuilds the option chain from it. For the nearest
expiry it reports open interest by strike, maximum pain, the strikes carrying
the largest call/put open interest, and the put-call ratio.

Open interest is positions, not direction: a large call OI can be writing or
buying. Treat the levels as reference points, not signals.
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
FLOWS = os.path.join(ROOT, ".agents", "skills", "nse-trader-flows", "scripts")
if FLOWS not in sys.path:
    sys.path.insert(0, FLOWS)

import nsemkt  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
BHAV_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{token}_F_0000.csv.zip"
INDICES = ("NIFTY", "BANKNIFTY")
TOP_STRIKES = 6


def as_int(v) -> int:
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return 0


def as_float(v) -> float | None:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def download_bhavcopy(days_back: int = 7):
    """Return (session_date, rows) for the latest available F&O bhavcopy."""
    today = dt.datetime.now(IST).date()
    for back in range(days_back):
        day = today - dt.timedelta(days=back)
        if day.weekday() >= 5:
            continue
        url = BHAV_URL.format(token=day.strftime("%Y%m%d"))
        try:
            raw = nsemkt.http_get(url, timeout=40, retries=0)
        except Exception:
            continue
        # http_get returns text; zip bytes need a binary fetch
        break
    else:
        return None, []

    # binary re-fetch (http_get decodes text, which corrupts a zip)
    import urllib.request
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "*/*",
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        blob = resp.read()

    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = z.namelist()[0]
        text = z.read(name).decode("utf-8", "replace")

    rows = list(csv.DictReader(io.StringIO(text)))
    return day.isoformat(), rows


def nearest_expiry(rows: list[dict], symbol: str) -> str | None:
    today = dt.datetime.now(IST).date().isoformat()
    dates = sorted({
        r["XpryDt"] for r in rows
        if r["TckrSymb"] == symbol and r["FinInstrmTp"] == "IDO" and r["XpryDt"] >= today
    })
    return dates[0] if dates else None


def build_chain(rows: list[dict], symbol: str, expiry: str) -> dict:
    strikes: dict[float, dict] = {}
    underlying = None

    for r in rows:
        if r["TckrSymb"] != symbol or r["FinInstrmTp"] != "IDO" or r["XpryDt"] != expiry:
            continue
        strike = as_float(r["StrkPric"])
        if strike is None:
            continue
        underlying = as_float(r["UndrlygPric"]) or underlying
        cell = strikes.setdefault(strike, {
            "strike": strike, "call_oi": 0, "put_oi": 0,
            "call_chg_oi": 0, "put_chg_oi": 0,
            "call_vol": 0, "put_vol": 0,
        })
        oi = as_int(r["OpnIntrst"])
        chg = as_int(r["ChngInOpnIntrst"])
        vol = as_int(r["TtlTradgVol"])
        if r["OptnTp"] == "CE":
            cell["call_oi"] += oi
            cell["call_chg_oi"] += chg
            cell["call_vol"] += vol
        else:
            cell["put_oi"] += oi
            cell["put_chg_oi"] += chg
            cell["put_vol"] += vol

    chain = [strikes[k] for k in sorted(strikes)]
    total_call = sum(c["call_oi"] for c in chain)
    total_put = sum(c["put_oi"] for c in chain)

    # Maximum pain: the strike where option buyers lose the most (writers gain
    # the most) if expiry settled there.
    pain = []
    for candidate in chain:
        k = candidate["strike"]
        loss = 0.0
        for c in chain:
            if c["call_oi"] and k > c["strike"]:
                loss += c["call_oi"] * (k - c["strike"])
            if c["put_oi"] and k < c["strike"]:
                loss += c["put_oi"] * (c["strike"] - k)
        pain.append((k, loss))
    max_pain = min(pain, key=lambda x: x[1])[0] if pain else None

    top_call = sorted(chain, key=lambda c: c["call_oi"], reverse=True)[:TOP_STRIKES]
    top_put = sorted(chain, key=lambda c: c["put_oi"], reverse=True)[:TOP_STRIKES]

    atm = None
    if underlying and chain:
        atm = min(chain, key=lambda c: abs(c["strike"] - underlying))["strike"]

    # Where writing is concentrated. Call writers sell strikes above spot and
    # put writers sell strikes below it, so the biggest open interest on each
    # side of the underlying is the best available proxy for the writer wall.
    # OI above spot = resistance; OI below spot = support.
    calls_above = [c for c in chain if c["call_oi"] and (not underlying or c["strike"] > underlying)]
    puts_below = [c for c in chain if c["put_oi"] and (not underlying or c["strike"] < underlying)]
    call_writer = max(calls_above, key=lambda c: c["call_oi"], default=None)
    put_writer = max(puts_below, key=lambda c: c["put_oi"], default=None)

    # Nearest meaningful level, not the biggest one far away: among strikes
    # holding at least a quarter of the side's peak open interest, take the one
    # closest to spot. Call OI above spot reads as resistance, put OI below as
    # support.
    def nearest_level(pool: list[dict], oi_key: str, chg_key: str) -> dict | None:
        """Of the three biggest OI strikes on this side, whichever sits closest."""
        if not pool or not underlying:
            return None
        top3 = sorted(pool, key=lambda c: c[oi_key], reverse=True)[:3]
        pick = min(top3, key=lambda c: abs(c["strike"] - underlying))
        return {"strike": pick["strike"], "oi": pick[oi_key], "chg_oi": pick[chg_key],
                "distance": round(abs(pick["strike"] - underlying), 2)}

    resistance = [nearest_level(calls_above, "call_oi", "call_chg_oi")]
    support = [nearest_level(puts_below, "put_oi", "put_chg_oi")]
    resistance = [r for r in resistance if r]
    support = [s for s in support if s]

    return {
        "symbol": symbol,
        "expiry": expiry,
        "underlying": underlying,
        "atm_strike": atm,
        "max_pain": max_pain,
        "pcr_oi": round(total_put / total_call, 2) if total_call else None,
        "total_call_oi": total_call,
        "total_put_oi": total_put,
        "max_call_oi_strike": top_call[0]["strike"] if top_call else None,
        "max_put_oi_strike": top_put[0]["strike"] if top_put else None,
        "call_writer": ({"strike": call_writer["strike"], "oi": call_writer["call_oi"],
                         "chg_oi": call_writer["call_chg_oi"]} if call_writer else None),
        "put_writer": ({"strike": put_writer["strike"], "oi": put_writer["put_oi"],
                        "chg_oi": put_writer["put_chg_oi"]} if put_writer else None),
        "resistance": resistance,
        "support": support,
        "top_call_oi": [{"strike": c["strike"], "oi": c["call_oi"], "chg": c["call_chg_oi"]} for c in top_call],
        "top_put_oi": [{"strike": c["strike"], "oi": c["put_oi"], "chg": c["put_chg_oi"]} for c in top_put],
        "strikes": chain,
    }


def to_markdown(payload: dict) -> str:
    lines = ["# Index options - open interest and max pain", "",
             f"Generated {payload['generated_ist']} IST  |  bhavcopy session "
             f"**{payload.get('session') or 'unavailable'}**", ""]

    if not payload.get("indices"):
        lines += ["No index option data available.", ""]
        if payload.get("errors"):
            lines += ["## Warnings", ""] + [f"- {e}" for e in payload["errors"]]
        return "\n".join(lines) + "\n"

    for idx in payload["indices"]:
        lines += [f"## {idx['symbol']}  (expiry {idx['expiry']})", "",
                  f"- Underlying: **{idx['underlying']}**  |  ATM strike: **{idx['atm_strike']}**",
                  f"- **Max pain: {idx['max_pain']}**",
                  f"- Most call writing above spot: **{(idx.get('call_writer') or {}).get('strike')}** "
                  f"({(idx.get('call_writer') or {}).get('oi')} OI)",
                  f"- Most put writing below spot: **{(idx.get('put_writer') or {}).get('strike')}** "
                  f"({(idx.get('put_writer') or {}).get('oi')} OI)",
                  f"- PCR (put OI / call OI): **{idx['pcr_oi']}**", "",
                  "| Strike | Call OI | Chg | Put OI | Chg |", "|---:|---:|---:|---:|---:|"]
        rows = {c["strike"]: c for c in idx["strikes"]}
        show = sorted(set([c["strike"] for c in idx["top_call_oi"]] +
                          [c["strike"] for c in idx["top_put_oi"]] +
                          ([idx["max_pain"]] if idx["max_pain"] else [])))
        for k in show:
            c = rows.get(k, {})
            lines.append(f"| {k:,.0f} | {c.get('call_oi', 0):,} | {c.get('call_chg_oi', 0):,} | "
                         f"{c.get('put_oi', 0):,} | {c.get('put_chg_oi', 0):,} |")
        lines.append("")

    lines += ["---", "",
              "Open interest shows positions, not direction - heavy call OI can be writing or buying. "
              "Max pain is a mechanical calculation, not a prediction. Analysis only, no orders."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Index option OI, max pain and PCR from NSE bhavcopy.")
    ap.add_argument("--symbols", default="NIFTY,BANKNIFTY")
    ap.add_argument("--out", default=os.path.join("reports", "options"))
    args = ap.parse_args()

    payload = {
        "schema_version": "1.0",
        "generated_ist": dt.datetime.now(IST).isoformat(timespec="seconds"),
        "session": None,
        "indices": [],
        "errors": [],
    }

    session, rows = download_bhavcopy()
    payload["session"] = session
    if not rows:
        payload["errors"].append("F&O bhavcopy not available for the last few sessions")
    else:
        for symbol in [s.strip().upper() for s in args.symbols.split(",") if s.strip()]:
            expiry = nearest_expiry(rows, symbol)
            if not expiry:
                payload["errors"].append(f"{symbol}: no upcoming expiry in bhavcopy")
                continue
            try:
                payload["indices"].append(build_chain(rows, symbol, expiry))
            except Exception as exc:
                payload["errors"].append(f"{symbol}: {exc}")

    os.makedirs(args.out, exist_ok=True)
    json_path = os.path.join(args.out, "options.json")
    md_path = os.path.join(args.out, "options.md")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(payload))

    print("INDEX OPTIONS  session:", payload["session"])
    for idx in payload["indices"]:
        r = (idx.get("resistance") or [{}])[0]
        s = (idx.get("support") or [{}])[0]
        print(f"  {idx['symbol']:<10} expiry {idx['expiry']}  spot {idx['underlying']}  "
              f"max pain {idx['max_pain']}  PCR {idx['pcr_oi']}")
        print(f"  {'':<10} resistance {r.get('strike')} (+{r.get('distance')} pts, {r.get('oi')} OI)  |  "
              f"support {s.get('strike')} (-{s.get('distance')} pts, {s.get('oi')} OI)")
    print(f"  JSON    : {json_path}")
    print(f"  Markdown: {md_path}")
    for err in payload["errors"]:
        print(f"  warning: {err}")


if __name__ == "__main__":
    main()
