#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# A stand-in for Blender, for tests and pictures. It understands what the engine passes:
#   blender --background --factory-startup --python <script> -- --name N --shape S --out DIR --turntable K --lods L
# and writes what the real script writes: <slug>.glb, turntable-<i>.png, <slug>-lod<i>.glb and result.json.
# Without --background it records its arguments (the "Open in Blender" path) and exits.
# FAKE_BLENDER_MODE: ok (default) | fail (stderr, exit 1) | empty (exit 0, writes nothing)
# FAKE_BLENDER_PICTURES: a folder of PNG files used as the turntable pictures (cycled).
set -u
background=0; name="asset"; shape="crate"; out=""; turn=8; lods=2; script=""
all="$*"
if [ "${1:-}" = "--version" ]; then echo "Blender 4.2.0 (fake)"; exit 0; fi
while [ $# -gt 0 ]; do
  case "$1" in
    --background|-b) background=1 ;;
    --python) script="$2"; shift ;;
    --name) name="$2"; shift ;;
    --shape) shape="$2"; shift ;;
    --out) out="$2"; shift ;;
    --turntable) turn="$2"; shift ;;
    --lods) lods="$2"; shift ;;
  esac
  shift
done
if [ "$background" = 0 ]; then
  [ -n "${FAKE_BLENDER_ARGS_OUT:-}" ] && echo "$all" > "$FAKE_BLENDER_ARGS_OUT"
  exit 0
fi
mode="${FAKE_BLENDER_MODE:-ok}"
if [ "$mode" = "fail" ]; then
  echo "Error: Python: Traceback (most recent call last):" >&2
  echo "RuntimeError: Operator bpy.ops.export_scene.gltf.poll() failed, context is incorrect" >&2
  exit 1
fi
[ "$mode" = "empty" ] && exit 0
[ -f "$script" ] || { echo "no script at $script" >&2; exit 1; }
mkdir -p "$out"
slug="$(echo "$name" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9\n' '-' | sed 's/--*/-/g; s/^-//; s/-$//')"
printf 'glTF\x02\x00\x00\x00fake-%s-%s' "$shape" "$slug" > "$out/$slug.glb"
pics=()
if [ -n "${FAKE_BLENDER_PICTURES:-}" ]; then for f in "$FAKE_BLENDER_PICTURES"/*.png; do pics+=("$f"); done; fi
tj=""; i=0
while [ "$i" -lt "$turn" ]; do
  if [ "${#pics[@]}" -gt 0 ]; then cp "${pics[$((i % ${#pics[@]}))]}" "$out/turntable-$i.png"
  else echo "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==" | base64 -d > "$out/turntable-$i.png"; fi
  tj="$tj\"$out/turntable-$i.png\","
  i=$((i + 1))
done
lj=""; i=1
while [ "$i" -le "$lods" ]; do
  printf 'glTF\x02\x00\x00\x00lod%s' "$i" > "$out/$slug-lod$i.glb"
  lj="$lj\"$out/$slug-lod$i.glb\","
  i=$((i + 1))
done
printf '{"ok": true, "model": "%s", "turntable": [%s], "lods": [%s], "toolVersion": "4.2.0 (fake)", "triangles": 12}\n' \
  "$out/$slug.glb" "${tj%,}" "${lj%,}" > "$out/result.json"
exit 0
