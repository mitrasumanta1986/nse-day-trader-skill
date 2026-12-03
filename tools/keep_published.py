#!/usr/bin/env python3
"""Keep the newer of each generated report and the one the site already serves.

Every deploy starts from a fresh checkout, and the intraday panels (F&O, index
options, watchlist news) are only regenerated on one run in three. Without this
step the two runs in between would publish the committed reports again and the
panels would fall back a day at a time.

The published copy is only used when its timestamp is newer than the local one,
so a fresh local report always wins and a failed fetch just leaves the local
copy alone. Runs offline: pass --base "" to skip the fetch entirely.
"""

import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

# Reports regenerated on a slower cadence than the 5-minute site deploy, with
# the field that records when they were generated.
REPORTS = (
    ("reports/options/options.json", "generated_ist"),
    ("reports/fno/watchlist.json", "generated_ist"),
    ("reports/news/news.json", "generated_ist"),
    ("reports/market/market.json", "generated_ist"),
    ("reports/scan/watchlist.json", "generated_ist"),
    ("reports/fii/fii.json", "generated_ist"),
    ("reports/analysis/note.json", "generated_ist"),
)


def parse_stamp(value):
    """Parse an ISO timestamp, returning None when it is missing or malformed."""
    if not isinstance(value, str) or not value:
        return None
    try:
        stamp = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return stamp


def local_stamp(path, field):
    try:
        with open(path, encoding="utf-8") as fh:
            return parse_stamp(json.load(fh).get(field))
    except (OSError, ValueError):
        return None


def fetch(url):
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def keep_newer(base, path, field):
    url = f"{base.rstrip('/')}/{path}?nc={os.getpid()}"
    try:
        payload = fetch(url)
        remote = json.loads(payload)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"{path}: no published copy ({exc})")
        return False

    remote_stamp = parse_stamp(remote.get(field))
    local = local_stamp(path, field)
    if remote_stamp is None or (local is not None and remote_stamp <= local):
        print(f"{path}: local copy is not older")
        return False

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(remote, fh, indent=1)
        fh.write("\n")
    print(f"{path}: kept the published copy from {remote[field]}")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        default=os.environ.get("SITE_BASE", ""),
        help="published site URL; empty skips the fetch",
    )
    args = parser.parse_args(argv)

    if not args.base:
        print("keep_published: no SITE_BASE, keeping the local reports")
        return 0

    for path, field in REPORTS:
        keep_newer(args.base, path, field)
    return 0


if __name__ == "__main__":
    sys.exit(main())
