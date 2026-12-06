#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen pictures of the real taos-gamestudio executable: every room and state, dark and light, at the three
# window classes. Everything runs in a private home (HOME, XDG_*, TMPDIR, runtime dir), against the stand-in
# controller and stand-in tools of this folder; the offscreen platform opens no display.
#   shots.sh <apps build dir> <out dir>
#   SIZES="390x844 1920x1080 3840x1200"  VARIANTS="dark light"  ONLY=<regex on the state name>  THEME=graphite
set -euo pipefail
B=$1; OUT=$2
HERE="$(cd "$(dirname "$0")" && pwd)"
SIZES=${SIZES:-"390x844 1920x1080 3840x1200"}
VARIANTS=${VARIANTS:-"dark light"}
ONLY=${ONLY:-.}
mkdir -p "$OUT"
# FONTS=<folder of .ttf files>: the taOS typeface for the pictures (default: the fonts folder of whoever runs this)
FONTS=${FONTS:-$HOME/.fonts}
H=$(mktemp -d)
export LC_ALL=C.UTF-8
export HOME=$H XDG_DATA_HOME=$H/data XDG_CONFIG_HOME=$H/config XDG_CACHE_HOME=$H/cache XDG_RUNTIME_DIR=$H/rt TMPDIR=$H/tmp
mkdir -p "$XDG_RUNTIME_DIR" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$TMPDIR" "$H/rt-out" "$H/mirror"
chmod 700 "$XDG_RUNTIME_DIR" "$H/rt-out"
[ -d "$FONTS" ] && ln -s "$FONTS" "$H/.fonts"
export TAOS_APPEARANCE_MIRROR_DIR=$H/mirror TAOS_SYSTEM_APPEARANCE=$H/etc-appearance.json TAOS_SYSTEM_THEME_DIR=$H/system-themes
unset TAOS_APPEARANCE TAOS_THEME_DIR WAYLAND_DISPLAY DISPLAY
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TAOS_REDUCE_MOTION=1
export TAOS_THEME=${THEME:-graphite}
APP=$(find "$B" -type f -name taos-gamestudio -perm -u+x | head -n 1)
CLI=$(find "$B" -type f -name taos-game -perm -u+x | head -n 1)
SEED=$(find "$B" -type f -name taos-apps-seed-session -perm -u+x | head -n 1)
[ -n "$APP" ] && [ -n "$CLI" ] && [ -n "$SEED" ] || { echo "taos-gamestudio, taos-game or taos-apps-seed-session not found under $B" >&2; exit 1; }

# ---- the stand-in controller (our own process, stopped by its pid when the script ends)
python3 "$HERE/fake_game_controller.py" >"$H/fake.out" 2>"$H/fake.err" &
FAKE=$!
trap 'kill "$FAKE" 2>/dev/null || true; rm -rf "$H"' EXIT
for _ in $(seq 50); do grep -q LISTENING "$H/fake.out" 2>/dev/null && break; sleep 0.1; done
PORT=$(awk '/LISTENING/{print $2}' "$H/fake.out")
export TAOS_URL=http://127.0.0.1:$PORT
"$SEED" "$TAOS_URL" alex hunter2-secret-pw
post() { curl -s -m 5 -X POST "$TAOS_URL$1" -d "$2" >/dev/null; }

# ---- the stand-in tools and the pictures they hand back
ART=$H/art; python3 "$HERE/make_demo_art.py" images "$ART"
python3 "$HERE/make_demo_art.py" turntable "$H/turn-barrel" barrel
python3 "$HERE/make_demo_art.py" turntable "$H/turn-crate" crate
printf 'OggS-not-a-real-sound' > "$ART/Jump.ogg"
tools_on()  { export TAOS_GAME_BLENDER="$HERE/fake_blender.sh" TAOS_GAME_BLENDER_MCP="$HERE/fake_blender_mcp.sh"; }
tools_off() { export TAOS_GAME_BLENDER="" TAOS_GAME_BLENDER_MCP=""; }
export TAOS_GAME_GODOT="" TAOS_GAME_PREVIEW_WRAPPER=none
tools_on

# ---- three data folders: a studio in use, a new project with nothing in it, and nothing at all
FULL=$H/full; FRESH=$H/fresh; NONE=$H/none
g() { "$CLI" --dir "$1" "${@:2}" >/dev/null; }
g "$FULL" projects create --title "Harbour Lap" --template racing --prompt "A top-down racer on a harbour circuit at dusk."
sleep 1.1
g "$FULL" projects create --title "Lighthouse Rooms" --template first-person
sleep 1.1
g "$FULL" projects create --title "Rooftop Fox" --template runner --prompt "A fox crosses rooftops at night, with a double jump and a combo for near misses."
mkdir -p "$FULL/projects/old-sketch"; printf '{ "title": "Old sketch", ' > "$FULL/projects/old-sketch/game.json"
g "$FULL" assets import rooftop-fox "$ART/Fox runner.png" --licence own --author Alex --source made-here
g "$FULL" assets import rooftop-fox "$ART/Roof tiles.png" --licence CC0-1.0 --source pack --author "Open tiles pack"
g "$FULL" assets import rooftop-fox "$ART/Gem.png" --licence CC-BY-4.0 --author "Kay Lin"
g "$FULL" assets import rooftop-fox "$ART/Night sky.png"
g "$FULL" assets import rooftop-fox "$ART/Jump.ogg" --licence CC-BY-SA-4.0 --author "Sam Ode"
FAKE_BLENDER_PICTURES=$H/turn-barrel g "$FULL" assets create rooftop-fox --name "Oil barrel" --prompt "an old oil barrel for the rooftops" --agent alpha
g "$FULL" proposals accept rooftop-fox p-1 --by alex
python3 - "$CLI" "$FULL" "$H" <<'PY'
import json, subprocess, sys
cli, full, h = sys.argv[1:4]
def game(): return json.loads(subprocess.check_output([cli, "--dir", full, "projects", "show", "rooftop-fox"]))["project"]
def propose(title, summary, items):
    level = game()["level"]; level["items"] += items
    path = h + "/draft.json"
    json.dump({"title": title, "summary": summary, "agent": "alpha", "kind": "level", "level": level,
               "checks": [{"name": "Scene loads", "state": "passed"}, {"name": "20 second run", "state": "passed"},
                          {"name": "Frame budget", "state": "skipped"}]}, open(path, "w"))
    subprocess.check_call([cli, "--dir", full, "proposals", "create", "rooftop-fox", "--from", path], stdout=subprocess.DEVNULL)
propose("Widen the first roof", "The first roof is two cells longer, so the opening jump is kinder.", [{"kind": "ground", "x": 9, "y": 14, "w": 2, "h": 4}])
subprocess.check_call([cli, "--dir", full, "proposals", "accept", "rooftop-fox", "p-2", "--by", "alex"], stdout=subprocess.DEVNULL)
propose("Add a high ledge with a gem", "A ledge above the last roof and a gem on it, to reward a well-timed double jump.",
        [{"kind": "block", "x": 25, "y": 9, "w": 4, "h": 1}, {"kind": "pickup", "x": 27, "y": 7, "w": 1, "h": 1}])
PY
FAKE_BLENDER_PICTURES=$H/turn-crate g "$FULL" assets create rooftop-fox --name "Supply crate" --prompt "a wooden supply crate" --agent alpha
g "$FRESH" projects create --title "Sky Garden" --template puzzle --prompt "A gardener pushes planters onto sunlit tiles."
mkdir -p "$NONE"
# frames for the stand-in engine: the level as the engine's own snapshot draws it
g "$FULL" preview start rooftop-fox; mkdir -p "$H/frames"; cp "$FULL/projects/rooftop-fox/.taos/snapshot.png" "$H/frames/0.png"; g "$FULL" preview stop rooftop-fox
export FAKE_GODOT_FRAMES=$H/frames

seed_chat() {
  post /__fake/chat '{"seed": true}'
  post /__fake/game '{"deny_channels": false}'
  post /__fake/chat '{"channels": [{"id": "ch-game", "name": "game-rooftop-fox", "type": "group", "description": "Game Studio: Rooftop Fox", "members": ["user", "alpha"], "created_at": 1, "last_message_at": 2, "last_preview": "", "last_preview_author": "", "settings": {}}]}'
  post /__fake/game '{"say": {"channel": "ch-game", "kind": "user", "content": "The first jump is too hard. Can you make the opening kinder?"}}'
  post /__fake/game '{"say": {"channel": "ch-game", "content": "I made the first roof two cells longer. taos-game://proposal/rooftop-fox/p-2"}}'
  post /__fake/game '{"say": {"channel": "ch-game", "kind": "user", "content": "Better. Now add something to aim for near the end."}}'
  post /__fake/game '{"say": {"channel": "ch-game", "content": "Here is a ledge above the last roof with a gem on it. The scene loads and a 20 second run passes. taos-game://proposal/rooftop-fox/p-3"}}'
}

shot() { # name size delay args...
  local name=$1 size=$2 delay=$3; shift 3
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE=$size TAOS_SCREENSHOT_DELAY_MS=$delay "$APP" "$@" >/dev/null 2>"$OUT/$name.log" \
    || echo "shot $name failed ($?)"
  [ -s "$OUT/$name.log" ] || rm -f "$OUT/$name.log"
}
want() { [[ "$1" =~ $ONLY ]]; }

for variant in $VARIANTS; do
  export TAOS_THEME_VARIANT=$variant
  for size in $SIZES; do
    w=${size%%x*}
    k=$([ "$w" -lt 760 ] && echo phone || { [ "$w" -ge 2400 ] && echo ultrawide || echo desktop; })
    p="$k-$variant"
    seed_chat
    export TAOS_GAME_DIR=$FULL
    want home          && shot "home-$p" "$size" 3500
    want home-loading  && TAOS_GAME_HOLD_LOADING=1 shot "home-loading-$p" "$size" 2500
    want home-empty    && TAOS_GAME_DIR=$NONE shot "home-empty-$p" "$size" 3000
    want create        && shot "create-$p" "$size" 3500 --room create --template arena --prompt "A snowball fight in a village square, two teams and three forts to hold."
    want shape-snapshot && shot "shape-snapshot-$p" "$size" 4500 --project rooftop-fox --room shape
    want shape-live    && TAOS_GAME_GODOT="$HERE/fake_godot.sh" FAKE_GODOT_MODE=run shot "shape-live-$p" "$size" 4500 --project rooftop-fox --room shape
    want shape-loading && TAOS_GAME_GODOT="$HERE/fake_godot.sh" FAKE_GODOT_MODE=silent shot "shape-loading-$p" "$size" 4000 --project rooftop-fox --room shape
    want shape-error   && TAOS_GAME_GODOT="$HERE/fake_godot.sh" FAKE_GODOT_MODE=fail shot "shape-error-$p" "$size" 4500 --project rooftop-fox --room shape
    want shape-paused  && TAOS_GAME_GODOT="$HERE/fake_godot.sh" FAKE_GODOT_MODE=few shot "shape-paused-$p" "$size" 4500 --project rooftop-fox --room shape
    want shape-empty   && shot "shape-empty-$p" "$size" 3000 --room shape
    want assets        && shot "assets-$p" "$size" 4500 --project rooftop-fox --room assets
    want assets-detail && shot "assets-detail-$p" "$size" 4500 --project rooftop-fox --room assets --asset oil-barrel.glb
    want assets-image  && shot "assets-image-$p" "$size" 4500 --project rooftop-fox --room assets --asset night-sky.png
    want assets-import && shot "assets-import-$p" "$size" 4500 --project rooftop-fox --room assets --panel import
    want assets-create && shot "assets-create-$p" "$size" 4500 --project rooftop-fox --room assets --panel create
    if want assets-noblender; then tools_off; shot "assets-noblender-$p" "$size" 4500 --project rooftop-fox --room assets --panel create; tools_on; fi
    want assets-nomatch && shot "assets-nomatch-$p" "$size" 4500 --project rooftop-fox --room assets --filter other
    want assets-noproject && shot "assets-noproject-$p" "$size" 3000 --room assets
    want assets-empty  && TAOS_GAME_DIR=$FRESH shot "assets-empty-$p" "$size" 4500 --project sky-garden --room assets
    want play          && shot "play-$p" "$size" 3000 --project rooftop-fox --room play
    want team          && shot "team-$p" "$size" 3000 --project rooftop-fox --room team
    want publish       && shot "publish-$p" "$size" 3000 --project rooftop-fox --room publish
    # the agent panel's own states (its own tab on a phone, the right-hand panel elsewhere)
    r=$([ "$k" = phone ] && echo agent || echo shape)
    want agent-thread  && shot "agent-thread-$p" "$size" 4500 --project rooftop-fox --room "$r"
    if want agent-working; then
      (sleep 2.5; post /__fake/game '{"thinking": {"channel": "ch-game", "slug": "alpha", "state": "start", "phase": "tool", "detail": "main.tscn"}}') &
      later=$!
      shot "agent-working-$p" "$size" 5000 --project rooftop-fox --room "$r"; wait "$later"
    fi
    if want agent-missing; then
      post /__fake/game '{"say": {"channel": "ch-game", "content": "I also tried a moving platform. taos-game://proposal/rooftop-fox/p-41"}}'
      shot "agent-missing-$p" "$size" 4500 --project rooftop-fox --room "$r"; seed_chat
    fi
    want agent-new     && TAOS_GAME_DIR=$FRESH shot "agent-new-$p" "$size" 4500 --project sky-garden --room "$r"
    if want agent-error; then
      seed_chat; post /__fake/game '{"deny_channels": true}'; rm -rf "$H/fresh2"; cp -r "$FRESH" "$H/fresh2"
      python3 -I -c "import json,sys; p=sys.argv[1]; d=json.load(open(p)); d['channel']=''; json.dump(d, open(p,'w'))" "$H/fresh2/projects/sky-garden/game.json"
      TAOS_GAME_DIR=$H/fresh2 shot "agent-error-$p" "$size" 4500 --project sky-garden --room "$r"; seed_chat
    fi
    if want agent-noagent; then
      post /__fake/game '{"no_agents": true}'; shot "agent-noagent-$p" "$size" 4500 --project rooftop-fox --room "$r"; seed_chat
    fi
    want agent-signedout && XDG_RUNTIME_DIR=$H/rt-out shot "agent-signedout-$p" "$size" 3500 --project rooftop-fox --room "$r"
    want agent-noproject && shot "agent-noproject-$p" "$size" 3000 --room "$([ "$k" = phone ] && echo agent || echo home)"
    want more          && [ "$k" = phone ] && shot "more-$p" "$size" 3000 --room more
  done
done
ls "$OUT" | grep -c png || true
