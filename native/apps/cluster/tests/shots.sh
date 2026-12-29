#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-cluster executable against the fake controller.
#   shots.sh <build dir> <out dir> [theme ...]      (default themes: graphite)
# Each theme is rendered dark and light, at 1280x800, 3840x1200 and 390x844.
# The grab waits until the page has drawn its data. Uses a private
# XDG_RUNTIME_DIR; the fake controller is started and stopped here.
set -euo pipefail
B=$1; OUT=$2; shift 2
THEMES=${*:-graphite}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
export XDG_RUNTIME_DIR="$(mktemp -d)"; chmod 700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TAOS_SCREENSHOT_DELAY_MS=${DELAY:-2500}
python3 "$HERE/fake_cluster_controller.py" > "$XDG_RUNTIME_DIR/fake.out" &
FAKE=$!
trap 'kill $FAKE 2>/dev/null || true' EXIT
for _ in $(seq 50); do grep -q LISTENING "$XDG_RUNTIME_DIR/fake.out" && break; sleep 0.1; done
PORT=$(awk '/LISTENING/{print $2}' "$XDG_RUNTIME_DIR/fake.out")
export TAOS_URL="http://127.0.0.1:$PORT"
"$B/tests/taos-apps-seed-session" "$TAOS_URL" alex hunter2-secret-pw
curl -s -X POST "$TAOS_URL/__fake/config" -d '{"devices":"seed"}' >/dev/null
shot() { # name size args...
  local name=$1 size=$2; shift 2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" "$B/cluster/taos-cluster" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  shot "devices-1280-$p" 1280x800
  shot "devices-3840-$p" 3840x1200
  shot "devices-390-$p" 390x844
  shot "device-390-$p" 390x844 --device phone-1
  shot "machines-1280-$p" 1280x800 --page machines
  shot "machines-3840-$p" 3840x1200 --page machines
  shot "machines-390-$p" 390x844 --page machines
done; done
ls -la "$OUT" | awk '{print $5, $9}'
