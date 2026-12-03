#!/bin/bash
# Speed check for trk: 20 cold runs per command against a throwaway copy of the data, prints median ms.
# Usage: bin/bench.sh [runs]     (default 20)
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
N="${1:-20}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export TRK_DB="$TMP/bench.db"
"$HERE/bin/trk" demo >/dev/null
python3 - "$HERE/bin/trk" "$N" <<'PY'
import subprocess, sys, time, statistics
trk, n = sys.argv[1], int(sys.argv[2])
cmds = [("trk ls", ["ls"]), ("trk show 1", ["show", "1"]), ("trk q needs_me", ["q", "needs_me"]),
        ("trk set 1 health=amber", ["set", "1", "health=amber"]),
        ("trk search billing", ["search", "billing"])]
base = []
for _ in range(n):
    t = time.perf_counter(); subprocess.run(["python3", "-c", "pass"], stdout=subprocess.DEVNULL); base.append((time.perf_counter() - t) * 1000)
print("%-28s %6.1f ms  (bare python3 -c pass, for reference)" % ("python startup", statistics.median(base)))
for label, a in cmds:
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        subprocess.run([trk] + a, stdout=subprocess.DEVNULL, check=True)
        ts.append((time.perf_counter() - t) * 1000)
    print("%-28s %6.1f ms  (median of %d; min %.1f, max %.1f)" % (label, statistics.median(ts), n, min(ts), max(ts)))
PY
