#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-models executable against the fake controller.
#   shots.sh <build dir> <out dir> [theme ...]      (default themes: graphite)
# Renders On your computers, Cloud services, and Offline model in dark and light
# at desktop (1240x800) and phone (390x844), or at the sizes in SHOT_SIZES.
# States that need a press (a refusal, a shared key) are saved by tst_models_fixes
# when TAOS_SHOT_DIR is set.
set -euo pipefail
B=$1; OUT=$2; shift 2
THEMES=${*:-graphite}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
export XDG_RUNTIME_DIR="$(mktemp -d)"; chmod 700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software}
python3 "$HERE/fake_providers_controller.py" > "$XDG_RUNTIME_DIR/fake.out" &
FAKE=$!
trap 'kill $FAKE 2>/dev/null || true' EXIT
for _ in $(seq 50); do grep -q LISTENING "$XDG_RUNTIME_DIR/fake.out" && break; sleep 0.1; done
PORT=$(awk '/LISTENING/{print $2}' "$XDG_RUNTIME_DIR/fake.out")
export TAOS_URL="http://127.0.0.1:$PORT"
signin() {
  rm -f "$XDG_RUNTIME_DIR/taos/session"
  "$B/tests/taos-apps-seed-session" "$TAOS_URL" alex hunter2-secret-pw
}
ctl() { curl -s -X POST "$TAOS_URL/__fake/config" -d "$1" >/dev/null; }
clean() { ctl '{"reset":true}'; signin
          ctl '{"seed":"design","member":false,"fail":null,"delay_ms":0}'; }
shot() {
  local name=$1 size=$2; shift 2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-2500}" \
    "$B/models/taos-models" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  clean
  for size in ${SHOT_SIZES:-1240x800 390x844}; do
    w=${size%x*}
    shot "computers-$w-$p" "$size" --page computers
    shot "cloud-$w-$p" "$size" --page cloud --provider OpenRouter
    shot "offline-$w-$p" "$size" --page offline
    shot "priority-sheet-$w-$p" "$size" --page cloud --provider OpenRouter --sheet priority
  done
  shot "cloud-list-390-$p" 390x844 --page cloud
done; done
ls "$OUT"/*.png | wc -l
