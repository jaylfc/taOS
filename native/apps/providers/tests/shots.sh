#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-providers executable against the fake controller.
#   shots.sh <build dir> <out dir> [theme ...]      (default themes: graphite)
# Every state, dark and light, at 1240x800, 3840x1200 and 390x844 (the list and a page also at
# 360x780 and 1920x1080). Uses a private XDG_RUNTIME_DIR; the fake controller is started and
# stopped here. No real key is involved: the fake holds placeholder values.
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
signin() { # a fresh sign-in: a session file from before a reset would race the new one
  rm -f "$XDG_RUNTIME_DIR/taos/session"
  "$B/tests/taos-apps-seed-session" "$TAOS_URL" alex hunter2-secret-pw
}
ctl() { curl -s -X POST "$TAOS_URL/__fake/config" -d "$1" >/dev/null; }
clean() { ctl '{"reset":true}'; signin
          ctl '{"seed":"design","member":false,"fail":null,"delay_ms":0}'; }
shot() { # name size args...
  local name=$1 size=$2; shift 2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-2500}" \
    "$B/providers/taos-providers" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  clean
  for size in 1240x800 3840x1200 390x844; do
    w=${size%x*}
    shot "add-$w-$p" "$size" --sheet add
    shot "form-$w-$p" "$size" --sheet form:deepseek
    shot "programs-$w-$p" "$size" --sheet form:ollama
    shot "key-$w-$p" "$size" --provider OpenRouter --sheet key
    shot "address-$w-$p" "$size" --provider Ollama --sheet address
    shot "remove-$w-$p" "$size" --provider "Nous Portal" --sheet remove
    shot "trouble-$w-$p" "$size" --provider "Nous Portal"
    shot "program-$w-$p" "$size" --provider Ollama
    shot "worker-$w-$p" "$size" --provider studio/llama-cpp
    shot "inline-key-$w-$p" "$size" --provider OpenAI
  done
  for size in 1240x800 1920x1080 3840x1200 390x844 360x780; do
    w=${size%x*}
    shot "page-$w-$p" "$size" --provider OpenRouter
  done
  shot "list-390-$p" 390x844
  shot "list-360-$p" 360x780
  ctl '{"member":true}'; signin
  shot "member-1240-$p" 1240x800; shot "member-390-$p" 390x844 --provider OpenAI
  clean; ctl '{"seed":"empty"}'
  shot "empty-1240-$p" 1240x800; shot "empty-390-$p" 390x844
  clean; ctl '{"delay_ms":20000,"delay_path":"/api/providers"}'
  shot "loading-1240-$p" 1240x800; shot "loading-390-$p" 390x844
  clean; ctl '{"fail":{"path":"/api/providers","method":"GET","status":500,"times":999}}'
  shot "error-1240-$p" 1240x800; shot "error-390-$p" 390x844
  clean; ctl '{"fail":{"path":"/api/agents","status":500,"times":999}}'
  shot "agents-unreadable-1240-$p" 1240x800 --provider "Nous Portal"
  clean # signed out: a runtime dir with no session file in it
  none=$(mktemp -d); chmod 700 "$none"
  XDG_RUNTIME_DIR="$none" shot "signed-out-1240-$p" 1240x800
  rm -rf "$none"
done; done
ls "$OUT"/*.png | wc -l
