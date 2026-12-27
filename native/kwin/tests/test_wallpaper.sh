#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-kwin-wallpaper with no monitor: kscreen-doctor then never answers (measured on KWin 6.3.6). The wallpaper
# program has to start all the same: an update restarts it while the monitor sleeps and goes back to the old version
# when it does not come up.
set -u
. "$(dirname "$0")/lib.sh"

# prepare DIR: the script with stand-ins for the programs it calls. The drawing program writes its arguments to DIR/drawn.
prepare() {
    mkdir -p "$1/bin" "$1/person"
    cp "$KWIN_DIR/wallpaper/taos-kwin-wallpaper" "$1/bin/"
    printf '#!/bin/sh\necho "$@" >"%s/drawn"\n' "$1" >"$1/bin/taos-kwin-swaybg"
    printf '#!/bin/sh\n[ ! -e "%s/no-monitor" ] || exec sleep 60\ncat "%s/screens.json"\n' "$1" "$1" >"$1/bin/kscreen-doctor"
    printf '#!/bin/sh\necho "{\\"variant\\": \\"dark\\"}"\n' >"$1/bin/taos-theme"
    # the picture file is named after the size it was asked for
    printf '#!/bin/sh\nf="%s/$5.png"; : >"$f"; echo "$f"\n' "$1" >"$1/bin/taos-wallpaper"
    chmod 755 "$1"/bin/*
    echo '{"outputs":[{"enabled":true,"currentModeId":"1","modes":[{"id":"1","size":{"width":3840,"height":1200}}]}]}' >"$1/screens.json"
}
run() { env -u XDG_CACHE_HOME HOME="$1/person" PATH="$1/bin:/usr/bin:/bin" timeout 20 "$1/bin/taos-kwin-wallpaper"; }

the_monitors_size_picks_the_picture() {
    local d rc; d=$(scratch); prepare "$d"
    run "$d"; cat "$d/drawn"; grep -q "/3840x1200.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}
with_no_monitor_it_still_starts() {
    local d rc; d=$(scratch); prepare "$d"; : >"$d/no-monitor"
    run "$d"; rc=$?; [ $rc -eq 0 ] || echo "not started, code $rc"
    grep -q "/3840x2160.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}
with_no_monitor_the_last_size_counts() {
    local d rc; d=$(scratch); prepare "$d"
    run "$d"; rm "$d/drawn"; : >"$d/no-monitor"
    run "$d"; cat "$d/drawn"; grep -q "/3840x1200.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}
a_damaged_note_of_the_size_is_not_used() {
    local d rc; d=$(scratch); prepare "$d"; : >"$d/no-monitor"
    mkdir -p "$d/person/.cache/taos"; echo '../../x --help' >"$d/person/.cache/taos/wallpaper-size"
    run "$d"; cat "$d/drawn"; grep -q "/3840x2160.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}

check the_monitors_size_picks_the_picture the_monitors_size_picks_the_picture
check with_no_monitor_it_still_starts with_no_monitor_it_still_starts
check with_no_monitor_the_last_size_counts with_no_monitor_the_last_size_counts
check a_damaged_note_of_the_size_is_not_used a_damaged_note_of_the_size_is_not_used
finish
