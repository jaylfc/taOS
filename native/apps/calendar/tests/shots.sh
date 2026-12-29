#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-calendar executable against the fake controller.
#   shots.sh <build dir> <out dir> [theme ...]      (default theme: graphite; also graphite-ice, graphite-mono, graphite-warm)
# The conflict and editor states need a press: tst_calendar_changes saves them when TAOS_SHOT_DIR is set.
set -euo pipefail
B=$1; OUT=$2; shift 2
THEMES=${*:-graphite}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
export XDG_RUNTIME_DIR="$(mktemp -d)"; chmod 700 "$XDG_RUNTIME_DIR"
export TMPDIR="$XDG_RUNTIME_DIR" XDG_CONFIG_HOME="$XDG_RUNTIME_DIR/config" XDG_DATA_HOME="$XDG_RUNTIME_DIR/data" XDG_CACHE_HOME="$XDG_RUNTIME_DIR/cache"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software}
export TZ=Europe/London LANG=en_GB.UTF-8 LC_ALL=en_GB.UTF-8 TAOS_CALENDAR_NOW=2026-12-29T09:20:00+00:00
python3 "$HERE/../../../testing/fake_controller.py" > "$XDG_RUNTIME_DIR/fake.out" &
FAKE=$!
trap 'kill $FAKE 2>/dev/null || true; rm -rf "$XDG_RUNTIME_DIR"' EXIT
for _ in $(seq 50); do grep -q LISTENING "$XDG_RUNTIME_DIR/fake.out" && break; sleep 0.1; done
PORT=$(awk '/LISTENING/{print $2}' "$XDG_RUNTIME_DIR/fake.out")
export TAOS_URL="http://127.0.0.1:$PORT"
ctl() { curl -s -X POST "$TAOS_URL/__fake/config" -d "$1" >/dev/null; }
signin() {
  rm -f "$XDG_RUNTIME_DIR/taos/session"
  "$B/tests/taos-apps-seed-session" "$TAOS_URL" alex hunter2-secret-pw
}
seed() { ctl "$(python3 "$HERE/shot_seed.py" "$1")"; }
shot() {
  local name=$1 size=$2; shift 2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-3000}" \
    "$B/calendar/taos-calendar" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  ctl '{"reset":true}'; signin; seed week
  shot "week-1440-$p" 1440x900
  shot "week-3840-$p" 3840x1200
  shot "day-1440-$p" 1440x900 --view day
  shot "month-1440-$p" 1440x900 --view month
  shot "details-1440-$p" 1440x900 --event design
  shot "editor-new-1440-$p" 1440x900 --new
  shot "phone-day-412-$p" 412x915
  shot "phone-sheet-412-$p" 412x915 --event design
  shot "phone-editor-412-$p" 412x915 --new
  seed empty
  shot "empty-1440-$p" 1440x900
  shot "empty-412-$p" 412x915
  rm -f "$XDG_RUNTIME_DIR/taos/session"
  shot "signed-out-1440-$p" 1440x900
done; done
# pictures from the change tests: the test host does not apply a theme, so there is one of each
TAOS_SHOT_DIR="$OUT" env -u TAOS_URL "$B/calendar/tests/tst_calendar_changes" aConflictSaysSoAndKeepsWhatWasTyped \
  createInTheEditorThenDeleteAndUndo >"$XDG_RUNTIME_DIR/states.log" 2>&1 || echo "state shots failed"
ls "$OUT"/*.png | wc -l
