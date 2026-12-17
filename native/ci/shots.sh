#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen screenshots of every native app's main window against the fake
# controllers (no real controller, private XDG_RUNTIME_DIR). Uses the apps' own
# TAOS_SCREENSHOT grab and their shots scripts.
#
# Each app is rendered at three fixed form factors, TAOS_FORM_FACTOR selecting
# the surface the shell reads:
#   phone-portrait  412x915 dp
#   phone-landscape 915x412 dp
#   desktop         1920x1080 dp
# Images are written to <out>/<form-factor>/<app>/*.png plus one SUMMARY.txt
# per form factor. The desktop pass is pixel-identical to today's output
# (desktop is the default surface, so TAOS_FORM_FACTOR=desktop changes nothing
# and the fixed desktop size matches the window the apps already draw).
#   native/ci/shots.sh <apps build> <activity build> <settings build> <out dir>
# Exit 1 if any form factor produced no image for an app.
set -uo pipefail
APPS=$(cd "${1:?apps build dir}" && pwd); ACT=$(cd "${2:?activity build dir}" && pwd)
SET=$(cd "${3:?settings build dir}" && pwd); OUT=$4
N=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
fail=0
report() { # form-factor app dir
  local n; n=$(find "$3" -name '*.png' 2>/dev/null | wc -l)
  echo "$1/$2: $n image(s)" | tee -a "$OUT/$1/SUMMARY.txt"
  [ "$n" -gt 0 ] || fail=1
}
run() { # form-factor app dir size cmd...
  local ff=$1 app=$2 dir=$3 size=$4; shift 4
  export TAOS_FORM_FACTOR="$ff"
  export TAOS_RENDER_SIZE="$size"
  mkdir -p "$dir"
  "$@" >"$dir/run.log" 2>&1 || echo "$app ($ff): script exited $? (see run.log)" | tee -a "$OUT/$ff/SUMMARY.txt"
  report "$ff" "$app" "$dir"
}
# one line per form factor: name size TAOS_FORM_FACTOR
FFS=(
  "phone-portrait 412x915 phone-portrait"
  "phone-landscape 915x412 phone-landscape"
  "desktop 1920x1080 desktop"
)
for spec in "${FFS[@]}"; do
  set -- $spec
  ff=$1; size=$2; envff=$3
  mkdir -p "$OUT/$ff"
  : >"$OUT/$ff/SUMMARY.txt"
  # notifications + decisions: the apps fake controller
  R=$(mktemp -d); chmod 700 "$R"
  python3 "$N/apps/tests/fake_apps_controller.py" >"$R/out" & FP=$!
  for _ in $(seq 50); do grep -q LISTENING "$R/out" 2>/dev/null && break; sleep 0.1; done
  URL="http://127.0.0.1:$(awk '/LISTENING/{print $2}' "$R/out")"
  run "$ff" notifications+decisions "$OUT/$ff/notifications-decisions" "$size" bash "$N/apps/tests/shots.sh" "$APPS" "$URL" alex hunter2-secret-pw "$OUT/$ff/notifications-decisions" fake "$size"
  kill $FP 2>/dev/null
  run "$ff" agents "$OUT/$ff/agents" "$size" bash "$N/apps/agents/tests/shots.sh" "$APPS" "$OUT/$ff/agents" "$size"
  run "$ff" messages "$OUT/$ff/messages" "$size" bash "$N/apps/messages/tests/shots.sh" "$APPS" "$OUT/$ff/messages" "$size"
  run "$ff" store "$OUT/$ff/store" "$size" bash "$N/apps/store/tests/shots.sh" "$APPS" "$OUT/$ff/store" "$size"
  run "$ff" survival "$OUT/$ff/survival" "$size" bash "$N/apps/survival/tests/shots.sh" "$APPS" "$OUT/$ff/survival" "$size"
  # settings: renders every page against fake engines itself
  mkdir -p "$OUT/$ff/settings"
  export XDG_RUNTIME_DIR="$R/rt"; mkdir -p "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
  SB=$(find "$SET" -type f -name settings-shots -o -type f -name settings_shots | head -n 1)
  if [ -n "$SB" ]; then run "$ff" settings "$OUT/$ff/settings" "$size" "$SB" "$OUT/$ff/settings" "$size"; else echo "$ff/settings: no shots binary found, skipped" | tee -a "$OUT/$ff/SUMMARY.txt"; fail=1; fi
  # activity: scene runner against its own fake
  python3 "$N/apps/activity/tests/fake_activity.py" "$N/testing/fake_controller.py" >"$R/act" 2>&1 & AP=$!
  for _ in $(seq 50); do grep -q LISTENING "$R/act" 2>/dev/null && break; sleep 0.1; done
  AURL="http://127.0.0.1:$(awk '/LISTENING/{print $2}' "$R/act")"
  AS=$(find "$ACT" -type f -name activity-shots | head -n 1)
  if [ -n "$AS" ]; then run "$ff" activity "$OUT/$ff/activity" "$size" "$AS" "$AURL" alex hunter2-secret-pw "$N/apps/activity/qml" "$OUT/$ff/activity" desktop light "$size"; else echo "$ff/activity: no shots binary found, skipped" | tee -a "$OUT/$ff/SUMMARY.txt"; fail=1; fi
  kill $AP 2>/dev/null
  rm -rf "$R"
done
exit $fail
