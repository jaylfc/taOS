#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# A stand-in for the engine binary, for tests and pictures: it understands the arguments the preview runner
# passes (--path, --write-movie <dir>/frame.png) and writes numbered frames the way the movie writer does.
# FAKE_GODOT_MODE: run (default, frames until stopped) | few (three frames, then exit 0) | fail (stderr, exit 3)
#                  | silent (no frame, ever)
# FAKE_GODOT_FRAMES: a folder of PNG files to cycle through (or FAKE_GODOT_FRAME: one PNG).
set -u
movie=""; path=""
while [ $# -gt 0 ]; do
  case "$1" in
    --version) echo "4.0.fake"; exit 0 ;;
    --write-movie) movie="$2"; shift ;;
    --path) path="$2"; shift ;;
  esac
  shift
done
mode="${FAKE_GODOT_MODE:-run}"
[ -n "${FAKE_GODOT_ARGS_OUT:-}" ] && echo "movie=$movie path=$path" > "$FAKE_GODOT_ARGS_OUT"
if [ "$mode" = "fail" ]; then
  echo "ERROR: Cannot open file 'res://main.tscn'." >&2
  echo "ERROR: Failed loading scene: res://main.tscn" >&2
  exit 3
fi
if [ "$mode" = "silent" ]; then
  while true; do sleep 1; done
fi
dir="$(dirname "$movie")"; base="$(basename "$movie" .png)"
mkdir -p "$dir"
frames=()
if [ -n "${FAKE_GODOT_FRAMES:-}" ]; then
  for f in "$FAKE_GODOT_FRAMES"/*.png; do frames+=("$f"); done
else
  frames=("${FAKE_GODOT_FRAME:?FAKE_GODOT_FRAME or FAKE_GODOT_FRAMES must be set}")
fi
n=0
while true; do
  src="${frames[$((n % ${#frames[@]}))]}"
  out="$(printf '%s/%s%08d.png' "$dir" "$base" "$n")"
  cp "$src" "$out.tmp" && mv "$out.tmp" "$out"
  n=$((n + 1))
  if [ "$mode" = "few" ] && [ "$n" -ge 3 ]; then exit 0; fi
  sleep 0.08
done
