#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-calculator executable.
#   shots.sh <build dir> <out dir> [theme ...]      (default theme: graphite)
# Every state, dark and light, on a desktop, on a phone and at the window's own size. No controller is needed.
set -euo pipefail
B=$1; OUT=$2; shift 2
THEMES=${*:-graphite}
mkdir -p "$OUT"
R=$(mktemp -d); chmod 700 "$R"
mkdir -m 700 "$R/rt" "$R/config" "$R/data" "$R/cache"
export XDG_RUNTIME_DIR="$R/rt" XDG_CONFIG_HOME="$R/config" XDG_DATA_HOME="$R/data" XDG_CACHE_HOME="$R/cache"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TAOS_URL=http://127.0.0.1:1
unset WAYLAND_DISPLAY DISPLAY
trap 'rm -rf "$R"' EXIT
shot() { # name size args...
  local name=$1 size=$2; shift 2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-900}" \
    "$B/calculator/taos-calculator" "$@" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}
SUMS='1250*4=C7/3=C0.1+0.2=C200+10%C12+3*4='
LONG=123456789012345678901234567890123456789*98765432109876543210+55555555555555555555=
for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  for size in 1440x900 412x915 390x844 360x560; do
    w=${size%x*}
    shot "empty-$w-$p" "$size"
    shot "result-$w-$p" "$size" --keys "$SUMS"
    shot "error-$w-$p" "$size" --keys 'C12/4=C8/0='
    shot "long-$w-$p" "$size" --keys "$LONG"
  done
  for size in 412x915 390x844; do
    w=${size%x*}
    shot "history-$w-$p" "$size" --keys "$SUMS" --page history
    shot "history-empty-$w-$p" "$size" --page history
    shot "paste-refused-$w-$p" "$size" --paste 'hello'
  done
  shot "result-3840-$p" 3840x1200 --keys "$SUMS"
done; done
ls "$OUT"/*.png | wc -l
