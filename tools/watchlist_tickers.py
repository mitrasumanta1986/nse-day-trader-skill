#!/usr/bin/env python3
"""Print a comma-separated ticker list for the news skill, derived from the
latest scan/F&O output so the news page follows whatever is actually moving."""

from __future__ import annotations

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FALLBACK = ["RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "SBIN", "AXISBANK"]


def load(path: str):
    try:
        with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def main() -> None:
    symbols: list[str] = []

    scan = load(os.path.join("reports", "scan", "watchlist.json"))
    if scan:
        symbols += [i.get("symbol") for i in scan.get("items", [])]

    fno = load(os.path.join("reports", "fno", "watchlist.json"))
    if fno:
        symbols += [i.get("symbol") for i in fno.get("long", [])[:8]]
        symbols += [i.get("symbol") for i in fno.get("short", [])[:8]]

    seen, out = set(), []
    for s in symbols:
        s = (s or "").strip().upper()
        if s and s not in seen:
            seen.add(s)
            out.append(s)

    print(",".join(out[:25] or FALLBACK))


if __name__ == "__main__":
    main()
