#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen screenshots of the Projects app against the fake controller (effects such as blur do not render
# offscreen; the rest does).
#   shots.sh <build dir> <out dir> [matrix|quick|probe]
#   shots.sh <build dir> <out dir> create              the new project form and the screen with no project, desktop
#                                                      and phone, dark and light (--new-project); THEMES and SIZES narrow or widen it
#   shots.sh <build dir> <out dir> tab <tab id>    that tab on desktop, ultrawide, mid and phone, dark and light (--tab)
# THEMES="a b" repeats the tab shots for each of those themes (TAOS_THEME); unset, the default theme. The themes
# are the shipped ones in native/shell/themes unless TAOS_THEME_DIR says otherwise.
# Needs python3. Starts the fake controller on a free port, seeds a desktop session, takes the shots, stops it.
set -euo pipefail
B=$1; OUT=$2; MODE=${3:-matrix}
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$OUT"
export XDG_RUNTIME_DIR="$(mktemp -d)"; chmod 700 "$XDG_RUNTIME_DIR"
# private everything: the app is single instance through a socket in TMPDIR and reads the person's settings
export TMPDIR="$XDG_RUNTIME_DIR" XDG_CONFIG_HOME="$XDG_RUNTIME_DIR/config" XDG_DATA_HOME="$XDG_RUNTIME_DIR/data" XDG_CACHE_HOME="$XDG_RUNTIME_DIR/cache"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TAOS_SCREENSHOT_DELAY_MS=${DELAY:-4500}
CACHE="$(mktemp -d)"; export TAOS_PROJECTS_CACHE="$CACHE"

python3 "$HERE/fake_projects_controller.py" > "$XDG_RUNTIME_DIR/fake.out" &
FAKE=$!
trap 'kill $FAKE 2>/dev/null || true' EXIT
for _ in $(seq 50); do grep -q LISTENING "$XDG_RUNTIME_DIR/fake.out" && break; sleep 0.1; done
PORT=$(grep -o '[0-9]*$' "$XDG_RUNTIME_DIR/fake.out")
URL="http://127.0.0.1:$PORT"
export TAOS_URL=$URL
"$B/tests/taos-apps-seed-session" "$URL" alex hunter2-secret-pw
ctl() { curl -s -X POST "$URL/__fake/projects" -d "$1" > /dev/null; }

# shot <name> <size> <variant> [app args...]
shot() {
  local name=$1 size=$2 variant=$3; shift 3
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE=$size TAOS_THEME_VARIANT=$variant \
    "$B/projects/taos-projects" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
  ls -la "$OUT/$name.png" 2>/dev/null | awk '{print $5, $9}'
}

if [ "$MODE" = quick ]; then
  shot quick-wide-dark 1920x1080 dark
  exit 0
fi

if [ "$MODE" = create ]; then
  for theme in ${THEMES:-default}; do
    suffix=""
    if [ -n "${THEMES:-}" ]; then
      export TAOS_THEME=$theme TAOS_THEME_DIR=${TAOS_THEME_DIR:-$HERE/../../../shell/themes}; suffix="-$theme"
    fi
    for size in ${SIZES:-1280x820 1920x1080 3840x1200 800x900 390x844}; do
      for variant in dark light; do
        ctl '{"seed":true}'
        rm -f "$CACHE"/*.json
        shot "new-project-$size-$variant$suffix" "$size" "$variant" --project prj-taos --new-project
        ctl '{"seed":true,"create":{"none":true}}'
        rm -f "$CACHE"/*.json
        shot "no-projects-$size-$variant$suffix" "$size" "$variant"
      done
    done
  done
  exit 0
fi

if [ "$MODE" = tab ]; then
  TAB=${4:?tab id}
  for theme in ${THEMES:-default}; do
    suffix=""
    if [ -n "${THEMES:-}" ]; then
      export TAOS_THEME=$theme TAOS_THEME_DIR=${TAOS_THEME_DIR:-$HERE/../../../shell/themes}; suffix="-$theme"
    fi
    for size in 1280x820 1920x1080 3840x1200 800x900 390x844; do
      for variant in dark light; do
        ctl '{"seed":true}'
        shot "tab-$TAB-$size-$variant$suffix" "$size" "$variant" --project prj-taos --tab "$TAB"
      done
    done
  done
  exit 0
fi

if [ "$MODE" = probe ]; then
  shot p-card-wide 1920x1080 dark --project prj-taos --card tsk-1009d6
  shot p-lanes-wide 1920x1080 light --project prj-taos --view lanes --group assignee
  shot p-phone 390x844 dark --project prj-taos
  shot p-phone-card 390x844 dark --project prj-taos --card tsk-1009d6
  shot p-phone-menu 390x844 light --project prj-taos --menu tsk-1009d7
  exit 0
fi

SIZES="1920x1080 3840x1200 390x844"
for size in $SIZES; do
  for variant in dark light; do
    t="${size}-${variant}"
    ctl '{"seed":true}'
    shot "board-kanban-$t" "$size" "$variant" --project prj-taos
    shot "board-lanes-$t" "$size" "$variant" --project prj-taos --view lanes --group assignee
    shot "card-$t" "$size" "$variant" --project prj-taos --card tsk-1009d6
    shot "newcard-$t" "$size" "$variant" --project prj-taos --new
    shot "menu-$t" "$size" "$variant" --project prj-taos --menu tsk-1009d7
    shot "filters-$t" "$size" "$variant" --project prj-taos --label ui --priority 2 --filters
    shot "empty-result-$t" "$size" "$variant" --project prj-taos --search zzzz-nothing
    shot "tray-$t" "$size" "$variant" --project prj-taos --tray
    shot "mywork-$t" "$size" "$variant" --project __mine__
    shot "empty-project-$t" "$size" "$variant" --project prj-empty
    shot "forbidden-$t" "$size" "$variant" --project prj-locked
  done
done

# states that need the controller away: with a cache, then without
for size in 1920x1080 390x844; do
  rm -f "$CACHE"/*.json; ctl '{"seed":true,"unreachable":false}'
  shot warm-$size "$size" dark --project prj-taos            # fills the cache
  ctl '{"unreachable":true}'
  shot unreachable-cache-$size "$size" dark --project prj-taos
  rm -f "$CACHE"/*.json
  shot unreachable-nocache-$size "$size" dark --project prj-taos
  ctl '{"unreachable":false}'
done
