#!/usr/bin/env python3
"""Keep last-good report data when a cloud run returns nothing.

NSE blocks requests from GitHub's runners (HTTP 403), so the scheduled job cannot
fetch option, FII/DII or F&O data. Rather than replacing good data with an empty
file, this copies a freshly generated report over the committed one only when the
named field actually contains data.

Usage:
    python tools/merge_report.py <new_file> <existing_file> <keys>

<keys> is a comma-separated list of dotted paths; any one of them holding data is
enough to replace the existing file.
"""

from __future__ import annotations

import json
import os
import shutil
import sys


def dig(payload, path: str):
    for part in path.split("."):
        if not isinstance(payload, dict):
            return None
        payload = payload.get(part)
    return payload


def has_data(payload, path: str) -> bool:
    value = dig(payload, path)
    if isinstance(value, (list, dict)):
        return len(value) > 0
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return value is not None


def main() -> None:
    if len(sys.argv) != 4:
        print("usage: merge_report.py <new> <existing> <keys>")
        sys.exit(2)

    new_path, existing_path, keys = sys.argv[1], sys.argv[2], sys.argv[3]

    try:
        with open(new_path, encoding="utf-8") as fh:
            fresh = json.load(fh)
    except Exception as exc:
        print(f"keep existing: new report unreadable ({exc})")
        return

    if not any(has_data(fresh, k.strip()) for k in keys.split(",") if k.strip()):
        print(f"keep existing: fresh report has no data for '{keys}'")
        return

    os.makedirs(os.path.dirname(existing_path) or ".", exist_ok=True)
    shutil.copyfile(new_path, existing_path)
    print(f"replaced {existing_path}")


if __name__ == "__main__":
    main()
