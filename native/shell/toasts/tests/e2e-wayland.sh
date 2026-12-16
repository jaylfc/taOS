#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-notifyd + taos-toasts under a private HEADLESS sway on a private session bus (never the person's seat,
# compositor or bus). Checks what offscreen tests cannot: the layer surface maps for the first toast, unmaps when the
# last one goes, maps again, follows a live position change, grows with the stack, and a restarted taos-toasts
# maps the live set at once. Reads the layer-shell traffic from WAYLAND_DEBUG.
#
#   TOASTS_BUILD=<shell build dir> QT_PLUGIN_PATH=<qt plugins incl. wayland-shell-integration/liblayer-shell.so> \
#       dbus-run-session -- native/shell/toasts/tests/e2e-wayland.sh
#
# Needs sway, notify-send, gdbus. Exits non-zero when any check fails.
set -u
B=${TOASTS_BUILD:?set TOASTS_BUILD to the shell build directory}
case "${DBUS_SESSION_BUS_ADDRESS:-}" in *"/run/user/"*) echo "run under dbus-run-session, not on the session bus" >&2; exit 2 ;; esac
RT=$(mktemp -d "${TMPDIR:-/tmp}/taos-toasts-wl.XXXXXX") || exit 1
chmod 700 "$RT"
export XDG_RUNTIME_DIR=$RT XDG_CONFIG_HOME=$RT/config XDG_DATA_HOME=$RT/data XDG_STATE_HOME=$RT/state
unset WAYLAND_DISPLAY SWAYSOCK DISPLAY
export WLR_RENDERER=${WLR_RENDERER:-pixman} WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1
SW= ND= TS=
cleanup() { for p in $TS $ND $SW; do kill "$p" 2>/dev/null; done; sleep 0.3; rm -rf "$RT"; }
trap cleanup EXIT INT TERM
printf 'output HEADLESS-1 resolution 1920x1080 position 0 0\n' >"$RT/sway.conf"
sway -c "$RT/sway.conf" >"$RT/sway.log" 2>&1 & SW=$!
n=0; until ls "$RT"/wayland-[0-9] >/dev/null 2>&1 || [ $n -gt 100 ]; do sleep 0.1; n=$((n + 1)); done
WAYLAND_DISPLAY=$(basename "$(ls "$RT"/wayland-[0-9] 2>/dev/null | head -n 1)"); export WAYLAND_DISPLAY
fails=0
ok() { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; fails=$((fails + 1)); }
# configure sizes (heights) seen so far, one per line, in a toasts log
heights() { grep -oE 'zwlr_layer_surface_v1#[0-9]+\.configure\([0-9]+, [0-9]+, [0-9]+\)' "$1" | sed -E 's/.*, ([0-9]+)\)$/\1/'; }
count() { grep -cE "$2" "$1"; }
[ -n "$WAYLAND_DISPLAY" ] || { bad "sway did not start"; cat "$RT/sway.log"; exit 1; }
CLI="$B/toasts/taos-toasts"
"$B/notifyd/taos-notifyd" >"$RT/notifyd.log" 2>&1 & ND=$!
sleep 1
WAYLAND_DEBUG=1 "$CLI" >"$RT/toasts.log" 2>&1 & TS=$!
sleep 2
gdbus call --session -d org.freedesktop.Notifications -o /org/freedesktop/Notifications \
    -m org.freedesktop.Notifications.GetCapabilities | grep -q inline-reply && ok "taos-toasts registered as the presenter" || bad "taos-toasts did not register"
"$CLI" set timeout 2 >/dev/null
L=$RT/toasts.log
notify-send -a Terminal "Build finished" "0 errors"; sleep 0.8
[ "$(count "$L" get_layer_surface)" -eq 1 ] && ok "the first toast maps a layer surface" || bad "no layer surface for the first toast"
[ "$(heights "$L" | tail -n 1)" -gt 80 ] && ok "the surface is as tall as the stack ($(heights "$L" | tail -n 1))" || bad "surface height $(heights "$L" | tail -n 1)"
sleep 2.5
[ "$(count "$L" 'zwlr_layer_surface_v1#[0-9]+\.destroy')" -eq 1 ] && ok "the surface unmaps when the last toast expires" || bad "the surface stayed after expiry"
notify-send -a Mail "Invoice" "Due on the 30th"; sleep 0.8
[ "$(count "$L" get_layer_surface)" -eq 2 ] && ok "the next toast maps it again" || bad "no surface for the next toast"
"$CLI" set position bottom-left >/dev/null; sleep 0.6
grep -q 'set_anchor(6)' "$L" && ok "a live position change moves it (bottom left)" || bad "position change not applied"
"$CLI" set timeout 30 >/dev/null
for i in 1 2 3 4 5 6; do notify-send -a "App$i" "Note $i" "body $i"; done; sleep 1.2
[ "$(heights "$L" | tail -n 1)" -gt 400 ] && ok "four cards and the overflow line ($(heights "$L" | tail -n 1))" || bad "stack height $(heights "$L" | tail -n 1)"
notify-send -u critical -a Backup "Disk almost full" "2 GB left"; sleep 0.5
kill "$TS"; wait "$TS" 2>/dev/null
WAYLAND_DEBUG=1 "$CLI" >"$RT/toasts2.log" 2>&1 & TS=$!
sleep 1.5
L=$RT/toasts2.log
[ "$(count "$L" get_layer_surface)" -eq 1 ] && [ "$(heights "$L" | tail -n 1)" -gt 80 ] \
    && ok "a restarted taos-toasts maps the live set at once ($(heights "$L" | tail -n 1))" || bad "restart showed nothing"
kill -0 "$TS" 2>/dev/null && ok "taos-toasts is still running" || bad "taos-toasts exited"
if grep -hiE 'wl_display#1\.error|protocol error|could not load|failed to create' "$RT"/toasts*.log "$RT/sway.log"; then
    bad "protocol or plugin errors above"
else
    ok "no protocol or plugin errors"
fi
echo "fails=$fails"
exit "$fails"
