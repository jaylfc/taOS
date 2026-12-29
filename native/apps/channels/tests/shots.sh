#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-channels executable against the fake controller.
#   shots.sh <build dir> <out dir> [theme ...]      (default themes: graphite)
# Every state, dark and light, at 1240x800 (the size the window opens at) and 390x844; the list with a page
# and one sheet also at 3840x1200. ONLY="page error" makes just the states whose name starts with one of these. Uses private XDG and temporary directories, so it cannot
# reach a running app; the fake controller is started and stopped here.
set -euo pipefail
B=$1; OUT=$2; shift 2
THEMES=${*:-graphite}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
R=$(mktemp -d); chmod 700 "$R"
mkdir -m 700 "$R/rt" "$R/none" "$R/tmp" "$R/config" "$R/data" "$R/cache"
export XDG_RUNTIME_DIR="$R/rt" XDG_CONFIG_HOME="$R/config" XDG_DATA_HOME="$R/data" XDG_CACHE_HOME="$R/cache" TMPDIR="$R/tmp"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TZ=${SHOT_TZ:-UTC}
unset WAYLAND_DISPLAY DISPLAY
python3 "$HERE/fake_channels_controller.py" > "$R/fake.out" &
FAKE=$!
trap 'kill $FAKE 2>/dev/null || true; rm -rf "$R"' EXIT
for _ in $(seq 50); do grep -q LISTENING "$R/fake.out" && break; sleep 0.1; done
PORT=$(awk '/LISTENING/{print $2}' "$R/fake.out")
export TAOS_URL="http://127.0.0.1:$PORT"
ctl() { curl -s -X POST "$TAOS_URL/__fake/config" -d "$1" >/dev/null; }
signin() { rm -f "$XDG_RUNTIME_DIR/taos/session"; "$B/tests/taos-apps-seed-session" "$TAOS_URL" alex hunter2-secret-pw; }
clean() { ctl '{"reset":true}'; ctl '{"member":false,"fail":null,"delay_ms":0,"delay_path":"/"}'; signin; }
shot() { # name size args...
  local name=$1 size=$2; shift 2
  [ -z "${ONLY:-}" ] || [[ " $ONLY " == *" ${name%%-*} "* ]] || return 0
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-2500}" \
    "$B/channels/taos-channels" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
for theme in $THEMES; do for variant in ${VARIANTS:-dark light}; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  clean
  for size in 1240x800 390x844; do
    w=${size%x*}
    shot "page-$w-$p" "$size" --item 2
    shot "new-$w-$p" "$size" --page new
    shot "fields-$w-$p" "$size" --page new:email
    shot "token-$w-$p" "$size" --page new:telegram
    shot "edit-$w-$p" "$size" --item 2 --page edit
    shot "remove-$w-$p" "$size" --item 1 --page remove
  done
  shot "list-390-$p" 390x844
  shot "page-3840-$p" 3840x1200 --item 4
  shot "new-3840-$p" 3840x1200 --page new
  ctl '{"member":true}'; signin
  shot "member-1240-$p" 1240x800; shot "member-390-$p" 390x844
  shot "member-add-1240-$p" 1240x800 --page new:telegram; shot "member-add-390-$p" 390x844 --page new:telegram
  clean; ctl '{"channels":[]}'
  shot "empty-1240-$p" 1240x800; shot "empty-390-$p" 390x844
  clean; ctl '{"delay_ms":20000,"delay_path":"/api/channels"}'
  shot "loading-1240-$p" 1240x800; shot "loading-390-$p" 390x844
  clean; ctl '{"fail":{"path":"/api/channels","status":500,"times":999}}'
  shot "error-1240-$p" 1240x800; shot "error-390-$p" 390x844
  XDG_RUNTIME_DIR="$R/none" shot "signed-out-1240-$p" 1240x800
  XDG_RUNTIME_DIR="$R/none" shot "signed-out-390-$p" 390x844
done; done
ls "$OUT"/*.png | wc -l
