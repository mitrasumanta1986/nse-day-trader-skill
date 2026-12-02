#!/usr/bin/env python3
"""Full FII / DII view for NSE: cash market plus equity derivatives (F&O).

Cash-market numbers come from NSE's published FII/DII aggregate. The F&O side
uses NSE's official participant-wise open interest and trading volume files for
equity derivatives, which break activity down by FII, DII, Proprietary and
Client, and by index/stock futures and options.

Output is a JSON + Markdown pair for the dashboard. Nothing here places an
order and no API key is required.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FLOWS = os.path.join(ROOT, ".agents", "skills", "nse-trader-flows", "scripts")
if FLOWS not in sys.path:
    sys.path.insert(0, FLOWS)

import nsemkt  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
OI_URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{token}.csv"
VOL_URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_vol_{token}.csv"

# column name -> short key, order matters for both files
COLUMNS = {
    "Future Index Long": "idx_fut_long",
    "Future Index Short": "idx_fut_short",
    "Future Stock Long": "stk_fut_long",
    "Future Stock Short": "stk_fut_short",
    "Option Index Call Long": "idx_call_long",
    "Option Index Put Long": "idx_put_long",
    "Option Index Call Short": "idx_call_short",
    "Option Index Put Short": "idx_put_short",
    "Option Stock Call Long": "stk_call_long",
    "Option Stock Put Long": "stk_put_long",
    "Option Stock Call Short": "stk_call_short",
    "Option Stock Put Short": "stk_put_short",
    "Total Long Contracts": "total_long",
    "Total Short Contracts": "total_short",
}


def num(value) -> int | None:
    try:
        return int(float(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


def parse_participant_csv(text: str) -> dict[str, dict]:
    """Parse an NSE participant-wise file into {participant: {column: value}}."""
    lines = text.splitlines()
    header_idx = next(
        (i for i, line in enumerate(lines) if "Client Type" in line), None
    )
    if header_idx is None:
        raise ValueError("participant header not found")

    reader = csv.reader(io.StringIO("\n".join(lines[header_idx:])))
    header = [h.strip() for h in next(reader)]
    keys = [COLUMNS.get(h) for h in header]

    out: dict[str, dict] = {}
    for row in reader:
        if not row or not row[0].strip():
            continue
        party = row[0].strip().upper()
        record = {}
        for key, cell in zip(keys, row):
            if key:
                record[key] = num(cell)
        out[party] = record
    return out


def derive(record: dict) -> dict:
    """Add net / ratio figures to a participant's raw counts."""
    def g(k):
        return record.get(k) or 0

    idx_fut_long, idx_fut_short = g("idx_fut_long"), g("idx_fut_short")
    idx_opt_long = g("idx_call_long") + g("idx_put_long")
    idx_opt_short = g("idx_call_short") + g("idx_put_short")
    stk_fut_long, stk_fut_short = g("stk_fut_long"), g("stk_fut_short")
    stk_opt_long = g("stk_call_long") + g("stk_put_long")
    stk_opt_short = g("stk_call_short") + g("stk_put_short")

    denom = idx_fut_long + idx_fut_short

    return {
        "raw": record,
        "index_fut_net": idx_fut_long - idx_fut_short,
        "index_fut_long_pct": round(idx_fut_long / denom * 100, 1) if denom else None,
        "index_opt_net": idx_opt_long - idx_opt_short,
        "stock_fut_net": stk_fut_long - stk_fut_short,
        "stock_opt_net": stk_opt_long - stk_opt_short,
        "total_net": (g("total_long") or 0) - (g("total_short") or 0),
    }


def fetch_pair(kind: str, url_tpl: str, days_back: int) -> tuple[str | None, str | None, str | None]:
    """Try today and earlier sessions until a file exists. Returns (iso_date, text, url)."""
    today = dt.datetime.now(IST).date()
    for back in range(days_back):
        day = today - dt.timedelta(days=back)
        if day.weekday() >= 5:  # skip weekends
            continue
        token = day.strftime("%d%m%Y")
        url = url_tpl.format(token=token)
        try:
            text = nsemkt.http_get(url, timeout=25, retries=0)
        except Exception:
            continue
        if text and "Client Type" in text:
            return day.isoformat(), text, url
    return None, None, None


def cash_flows() -> list[dict]:
    try:
        data = nsemkt.http_json(nsemkt.FIIDII_URL)
    except Exception as exc:
        return [{"error": str(exc)}]
    rows = []
    for row in data if isinstance(data, list) else []:
        parsed = nsemkt.parse_nse_flow_date(row.get("date"))
        rows.append({
            "category": (row.get("category") or "").strip(),
            "date": row.get("date"),
            "data_date": parsed.isoformat() if parsed else None,
            "buy_cr": nsemkt_num(row.get("buyValue")),
            "sell_cr": nsemkt_num(row.get("sellValue")),
            "net_cr": nsemkt_num(row.get("netValue")),
        })
    return rows


def nsemkt_num(value) -> float | None:
    try:
        return round(float(str(value).replace(",", "").strip()), 2)
    except (TypeError, ValueError):
        return None


def contract_notionals() -> tuple[str | None, dict[str, float]]:
    """Average rupee notional per contract, by instrument type.

    Participant-wise files report contract counts only, so value is estimated
    from the same session's bhavcopy: settlement price x board lot, averaged
    over every listed contract of that type. It is a notional estimate, not a
    traded value.
    """
    try:
        from option_chain import download_bhavcopy
    except Exception:
        return None, {}

    try:
        session, rows = download_bhavcopy()
    except Exception:
        return None, {}

    totals: dict[str, list] = {}
    for r in rows:
        kind = r.get("FinInstrmTp")
        if kind not in ("IDF", "STF", "IDO"):
            continue
        lot = num(r.get("NewBrdLotQty")) or 0
        px = nsemkt_num(r.get("SttlmPric")) or nsemkt_num(r.get("ClsPric")) or 0.0
        if lot > 0 and px > 0:
            slot = totals.setdefault(kind, [0.0, 0])
            slot[0] += px * lot
            slot[1] += 1

    return session, {k: (v[0] / v[1] if v[1] else 0.0) for k, v in totals.items()}


def build(days_back: int) -> dict:
    oi_date, oi_text, oi_url = fetch_pair("oi", OI_URL, days_back)
    vol_date, vol_text, vol_url = fetch_pair("vol", VOL_URL, days_back)

    payload = {
        "schema_version": "1.0",
        "generated_ist": dt.datetime.now(IST).isoformat(timespec="seconds"),
        "cash": cash_flows(),
        "fno": {
            "oi_date": oi_date,
            "volume_date": vol_date,
            "sources": [u for u in (oi_url, vol_url) if u],
            "open_interest": {},
            "traded_volume": {},
            "derived": {},
        },
        "errors": [],
    }

    if oi_text:
        try:
            parties = parse_participant_csv(oi_text)
            payload["fno"]["open_interest"] = parties
            payload["fno"]["derived"] = {p: derive(r) for p, r in parties.items()}
        except Exception as exc:
            payload["errors"].append(f"open interest: {exc}")

        # Rupee notional per contract type, then each participant's net position
        # expressed in crore so size is comparable across contracts.
        bhav_session, notional = contract_notionals()
        payload["fno"]["notional_session"] = bhav_session
        payload["fno"]["avg_contract_value"] = {k: round(v, 2) for k, v in notional.items()}
        values = {}
        for party, d in (payload["fno"].get("derived") or {}).items():
            values[party] = {
                "index_fut_cr": round(d["index_fut_net"] * notional.get("IDF", 0.0) / 1e7, 1)
                if notional.get("IDF") else None,
                "index_opt_cr": round(d["index_opt_net"] * notional.get("IDO", 0.0) / 1e7, 1)
                if notional.get("IDO") else None,
                "stock_fut_cr": round(d["stock_fut_net"] * notional.get("STF", 0.0) / 1e7, 1)
                if notional.get("STF") else None,
            }
        payload["fno"]["values_cr"] = values
        if not notional:
            payload["errors"].append("value estimate unavailable: bhavcopy not reachable")
    else:
        payload["errors"].append("open interest file not found for the last few sessions")

    if vol_text:
        try:
            payload["fno"]["traded_volume"] = parse_participant_csv(vol_text)
        except Exception as exc:
            payload["errors"].append(f"traded volume: {exc}")
    else:
        payload["errors"].append("traded volume file not found for the last few sessions")

    return payload


def to_markdown(p: dict) -> str:
    lines = [f"# FII / DII - cash and F&O", "",
             f"Generated {p['generated_ist']} IST", ""]

    lines += ["## Cash market", "", "| Category | Date | Buy (Cr) | Sell (Cr) | Net (Cr) |",
              "|---|---|---:|---:|---:|"]
    for row in p["cash"]:
        if "error" in row:
            lines.append(f"| cash data unavailable | | | | {row['error']} |")
            continue
        lines.append(f"| {row['category']} | {row.get('data_date') or '-'} | "
                     f"{row.get('buy_cr')} | {row.get('sell_cr')} | {row.get('net_cr')} |")

    fno = p["fno"]
    lines += ["", f"## Equity derivatives - open interest (contracts)", "",
              f"Session: **{fno['oi_date'] or 'unavailable'}**", "",
              "| Participant | Index fut net | Index fut long % | Index opt net | Stock fut net | Total net |",
              "|---|---:|---:|---:|---:|---:|"]
    for party, d in (fno.get("derived") or {}).items():
        lines.append(f"| {party} | {d['index_fut_net']:,} | {d['index_fut_long_pct']}% | "
                     f"{d['index_opt_net']:,} | {d['stock_fut_net']:,} | {d['total_net']:,} |")

    vol = fno.get("traded_volume") or {}
    if vol:
        lines += ["", f"## Equity derivatives - traded volume (contracts)", "",
                  f"Session: **{fno['volume_date'] or 'unavailable'}**", "",
                  "| Participant | Total long | Total short |", "|---|---:|---:|"]
        for party, r in vol.items():
            lines.append(f"| {party} | {(r.get('total_long') or 0):,} | {(r.get('total_short') or 0):,} |")

    if p["errors"]:
        lines += ["", "## Warnings", ""] + [f"- {e}" for e in p["errors"]]

    lines += ["", "---", "",
              "FII/DII cash figures are NSE's post-close aggregates for the displayed session. "
              "F&O figures are participant-wise contract counts from NSE archives, not rupee values. "
              "Positions, not intent - a large short book can be a hedge. Analysis only, no orders."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="FII/DII cash + F&O flows for NSE.")
    ap.add_argument("--days-back", type=int, default=7, help="how many sessions back to search for F&O files")
    ap.add_argument("--out", default=os.path.join("reports", "fii"), help="output folder")
    args = ap.parse_args()

    payload = build(args.days_back)
    os.makedirs(args.out, exist_ok=True)

    json_path = os.path.join(args.out, "fii.json")
    md_path = os.path.join(args.out, "fii.md")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(payload))

    def pick(prefix: str) -> dict:
        for row in payload["cash"]:
            if isinstance(row, dict) and (row.get("category") or "").upper().startswith(prefix):
                return row
        return {}

    fii_row, dii_row = pick("FII"), pick("DII")
    d = (payload["fno"].get("derived") or {}).get("FII", {})

    print("FII / DII  cash + F&O")
    print(f"  cash FII net : {fii_row.get('net_cr')} Cr   (session {fii_row.get('data_date')})")
    print(f"  cash DII net : {dii_row.get('net_cr')} Cr")
    print(f"  F&O session  : {payload['fno']['oi_date']}")
    print(f"  FII index futures net : {d.get('index_fut_net')} contracts "
          f"({d.get('index_fut_long_pct')}% long)")
    print(f"  FII index options net : {d.get('index_opt_net')} contracts")
    print(f"  FII stock futures net : {d.get('stock_fut_net')} contracts")
    print(f"  JSON   : {json_path}")
    print(f"  Markdown: {md_path}")
    for err in payload["errors"]:
        print(f"  warning: {err}")


if __name__ == "__main__":
    main()
