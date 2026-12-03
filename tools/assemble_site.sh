#!/usr/bin/env bash
# Build the published site into _site/.
#
# Both deploy workflows (daily.yml and live.yml) call this, so the dashboard,
# the reports and the cache-busting stamp can never drift apart.

set -euo pipefail

out=_site
rm -rf "$out"
mkdir -p "$out"

# Hash of the page sources. index.html carries the same value, so a browser can
# tell whether the HTML it is showing is older than the deployed one and reload
# past the 10-minute Pages cache (see checkBuild() in dashboard.html).
stamp=$(cat dashboard.html news.html | sha256sum | cut -c1-12)

sed "s/__BUILD_STAMP__/$stamp/g" dashboard.html > "$out/index.html"
cp news.html "$out/news.html"

if [ -d reports ]; then
  cp -r reports "$out/reports"
fi

python - "$stamp" "$out" <<'PY'
import datetime
import json
import os
import sys

stamp, out = sys.argv[1], sys.argv[2]
with open(os.path.join(out, "build.json"), "w", encoding="utf-8") as fh:
    json.dump({
        "site": stamp,
        "built_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }, fh, indent=1)
PY

echo "assembled $out with stamp $stamp"
