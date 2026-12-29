#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-memory executable against the fake controller.
#   shots.sh <build dir> <out dir> [full|short] [theme ...]   (default: full graphite)
# full: every state, dark and light, desktop, ultrawide and phone. short: the five pages at
# desktop and phone. Everything runs in a private directory; the fake controller is started
# and stopped here. QML warnings in a shot's log fail the run.
set -euo pipefail
B=$1; OUT=$2; MODE=${3:-full}; shift; shift; [ $# -gt 0 ] && shift
THEMES=${*:-graphite}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
WORK=$(mktemp -d)
for d in run tmp config data cache; do mkdir -p "$WORK/$d"; chmod 700 "$WORK/$d"; done
export XDG_RUNTIME_DIR="$WORK/run" TMPDIR="$WORK/tmp" XDG_CONFIG_HOME="$WORK/config"
export XDG_DATA_HOME="$WORK/data" XDG_CACHE_HOME="$WORK/cache"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software}
unset WAYLAND_DISPLAY DISPLAY
python3 "$HERE/fake_memory_controller.py" > "$WORK/fake.out" &
FAKE=$!
trap 'kill $FAKE 2>/dev/null || true; rm -rf "$WORK"' EXIT
for _ in $(seq 50); do grep -q LISTENING "$WORK/fake.out" && break; sleep 0.1; done
PORT=$(awk '/LISTENING/{print $2}' "$WORK/fake.out")
export TAOS_URL="http://127.0.0.1:$PORT"
ctl() { curl -s -X POST "$TAOS_URL/__fake/config" -d "$1" >/dev/null; }
signin() { rm -f "$XDG_RUNTIME_DIR/taos/session"; "$B/tests/taos-apps-seed-session" "$TAOS_URL" alex hunter2-secret-pw; }
clean() { ctl '{"reset":true}'; ctl '{"seed":"design","member":false,"fail":null,"delay_ms":0}'; signin; }
shot() { # name size args...
  local name=$1 size=$2; shift 2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-2200}" \
    "$B/memory/taos-memory" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
pages() { # size suffix
  local w=${1%x*}
  shot "overview-$w-$2" "$1" --page overview
  shot "sessions-$w-$2" "$1" --page sessions
  shot "how-$w-$2" "$1" --page how
  shot "agents-$w-$2" "$1" --page agents
  shot "settings-$w-$2" "$1" --page settings
}
for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  clean
  pages 1920x1080 "$p"; pages 390x844 "$p"; pages 1240x800 "$p"
  [ "$MODE" = full ] || continue
  pages 3840x1200 "$p"
  for size in 1920x1080 390x844; do
    w=${size%x*}; y=$(date -u -d yesterday +%F)
    shot "reader-$w-$p" "$size" --page sessions --date "$y" --item 41
    shot "search-$w-$p" "$size" --page sessions --query printer
    shot "agent-$w-$p" "$size" --page agents --item mira
    shot "model-$w-$p" "$size" --sheet model
    shot "service-$w-$p" "$size" --sheet service
    shot "rebuild-$w-$p" "$size" --sheet rebuild
  done
  shot "list-390-$p" 390x844
  ctl '{"member":true}'; signin
  shot "member-overview-1920-$p" 1920x1080
  shot "member-settings-390-$p" 390x844 --page settings
  clean; ctl '{"seed":"empty"}'
  for size in 1920x1080 390x844; do w=${size%x*}
    shot "empty-overview-$w-$p" "$size" --page overview
    shot "empty-sessions-$w-$p" "$size" --page sessions
    shot "empty-agents-$w-$p" "$size" --page agents
  done
  clean; ctl '{"delay_ms":20000,"delay_path":"/api/memory"}'
  shot "loading-overview-1920-$p" 1920x1080 --page overview
  shot "loading-overview-390-$p" 390x844 --page overview
  clean; ctl '{"fail":{"path":"/api/memory/","method":"GET","status":500,"times":999}}'
  for page in overview sessions settings; do shot "error-$page-1920-$p" 1920x1080 --page "$page"; done
  shot "error-overview-390-$p" 390x844 --page overview
  clean; ctl '{"memory":{"reachable":false}}'
  shot "unreachable-overview-1920-$p" 1920x1080 --page overview
  clean
  none=$(mktemp -d "$WORK/none.XXXX"); chmod 700 "$none"
  XDG_RUNTIME_DIR="$none" shot "signed-out-1920-$p" 1920x1080
done; done
echo "$(ls "$OUT"/*.png | wc -l) pictures"
if grep -lE '\.qml:[0-9]+|ReferenceError|TypeError|Unable to assign|non-existent' "$OUT"/*.log; then
  echo "QML warnings in the logs above"; exit 1
fi
