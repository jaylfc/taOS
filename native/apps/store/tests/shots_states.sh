#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen pictures of every state of the Store (discover, a section, an app free and with a licence question,
# installing, an update, search with and without results, web apps, themes, installed, loading, refused, signed out,
# offline), dark and light. Build the store_shots target first. Nothing of anyone's own data or screen is touched.
#   shots_states.sh <apps build dir> <out dir> [size ...]   (default: the desktop sizes, then the phone)
set -euo pipefail
B=$1; OUT=$2; shift 2
SIZES=${*:-"1240x800 1920x1080 3840x1200 800x900 390x844"}
BIN="$B/store/tests/store_shots"
[ -x "$BIN" ] || { echo "shots_states.sh: build the store_shots target first" >&2; exit 1; }
mkdir -p "$OUT"
# the pictures are drawn in Inter; taken from here before HOME is replaced below
export STORE_SHOTS_FONT_DIR=${STORE_SHOTS_FONT_DIR:-$HOME/.fonts}
H=$(mktemp -d); trap 'rm -rf "$H"' EXIT
mkdir -p "$H/rt" "$H/tmp" "$H/mirror"; chmod 700 "$H/rt"
export HOME=$H XDG_RUNTIME_DIR=$H/rt TMPDIR=$H/tmp XDG_CACHE_HOME=$H/cache
export TAOS_APPGROUPS_OWNER_DIR=$H/rt/taos TAOS_APPEARANCE_MIRROR_DIR=$H/mirror
export TAOS_SYSTEM_APPEARANCE=$H/etc-appearance.json TAOS_SYSTEM_THEME_DIR=$H/system-themes
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TAOS_THEME=graphite
unset TAOS_APPEARANCE TAOS_THEME_DIR
# WHICH=systemApps draws only the programs of Flathub and Debian; both run by default, each in its own process
WHICH=${WHICH:-"pictures systemApps"}
for variant in dark light; do for what in $WHICH; do
  desk=; phone=
  for s in $SIZES; do
    if [ "${s%x*}" -lt 500 ]; then phone+=${phone:+,}$s; else desk+=${desk:+,}$s; fi
  done
  if [ -n "$desk" ]; then
    TAOS_THEME_VARIANT=$variant TAOS_PHONE_CHROME=0 STORE_SHOTS_DIR=$OUT STORE_SHOTS_SIZES=$desk "$BIN" $what >"$OUT/$variant-$what-desktop.log" 2>&1 || echo "$variant desktop failed, see $OUT/$variant-$what-desktop.log"
  fi
  if [ -n "$phone" ]; then
    TAOS_THEME_VARIANT=$variant TAOS_PHONE_CHROME=1 STORE_SHOTS_DIR=$OUT STORE_SHOTS_SIZES=$phone "$BIN" $what >"$OUT/$variant-$what-phone.log" 2>&1 || echo "$variant phone failed, see $OUT/$variant-$what-phone.log"
  fi
done; done
ls "$OUT"/*.png | wc -l
