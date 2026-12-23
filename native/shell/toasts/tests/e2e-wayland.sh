#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-notifyd + taos-toasts under a private HEADLESS compositor (sway, or KWin with its virtual backend) on a private
# session bus (never the person's seat, compositor, bus or KDE settings). Checks what offscreen tests cannot: the layer surface maps for the first toast, unmaps when the
# last one goes, maps again, follows a live position change, grows with the stack, and a restarted taos-toasts
# maps the live set at once. Reads the layer-shell traffic from WAYLAND_DEBUG.
#
#   TOASTS_BUILD=<dir with toasts/taos-toasts and notifyd/taos-notifyd> \
#   QT_PLUGIN_PATH=<qt plugins incl. wayland-shell-integration/liblayer-shell.so> [TOASTS_COMPOSITOR=sway|kwin] \
#       dbus-run-session -- native/shell/toasts/tests/e2e-wayland.sh
#
# Needs gdbus and sway or kwin_wayland. KWin runs with --virtual, software compositing (KWIN_COMPOSE=Q), no lock
# screen and no global shortcuts, and private XDG config/data/cache dirs. Exits non-zero when any check fails.
set -u
B=${TOASTS_BUILD:?set TOASTS_BUILD to the shell build directory}
case "${DBUS_SESSION_BUS_ADDRESS:-}" in *"/run/user/"*) echo "run under dbus-run-session, not on the session bus" >&2; exit 2 ;; esac
RT=$(mktemp -d "${TMPDIR:-/tmp}/taos-toasts-wl.XXXXXX") || exit 1
chmod 700 "$RT"
export XDG_RUNTIME_DIR=$RT XDG_CONFIG_HOME=$RT/config XDG_DATA_HOME=$RT/data XDG_STATE_HOME=$RT/state XDG_CACHE_HOME=$RT/cache
COMP=${TOASTS_COMPOSITOR:-sway}
unset WAYLAND_DISPLAY SWAYSOCK DISPLAY
export WLR_RENDERER=${WLR_RENDERER:-pixman} WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1
SW= ND= TS=
# TOASTS_LOGS=<dir>: keep the compositor, notifyd and toasts logs (WAYLAND_DEBUG traces) there
cleanup() {
    for p in $TS $ND $SW; do kill "$p" 2>/dev/null; done; sleep 0.3
    [ -n "${TOASTS_LOGS:-}" ] && mkdir -p "$TOASTS_LOGS" && cp "$RT"/*.log "$TOASTS_LOGS"/ 2>/dev/null
    rm -rf "$RT"
}
trap cleanup EXIT INT TERM
if [ "$COMP" = kwin ]; then
    # KWin and the KDE libraries use the system Qt, never the shell's private one.
    env -u LD_LIBRARY_PATH -u QT_PLUGIN_PATH -u QML_IMPORT_PATH -u QT_QPA_PLATFORM KWIN_COMPOSE=Q \
        kwin_wayland --virtual --width 1920 --height 1080 --no-lockscreen --no-global-shortcuts --socket wayland-7 \
        >"$RT/compositor.log" 2>&1 & SW=$!
else
    printf 'output HEADLESS-1 resolution 1920x1080 position 0 0\n' >"$RT/sway.conf"
    sway -c "$RT/sway.conf" >"$RT/compositor.log" 2>&1 & SW=$!
fi
n=0; until ls "$RT"/wayland-[0-9] >/dev/null 2>&1 || [ $n -gt 300 ]; do sleep 0.1; n=$((n + 1)); done
WAYLAND_DISPLAY=$(basename "$(ls "$RT"/wayland-[0-9] 2>/dev/null | head -n 1)"); export WAYLAND_DISPLAY
fails=0
ok() { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; fails=$((fails + 1)); }
# The heights the surface was shown at, in order: the viewport destination Qt sets on every resize, or the
# compositor's configure. KWin answers only the first set_size with a configure and then shows the surface at the
# size the client sets (sway configures every change), so configure alone is not the size on screen.
heights() {
    grep -oE 'wp_viewport#[0-9]+\.set_destination\([0-9]+, [0-9]+\)|zwlr_layer_surface_v1#[0-9]+\.configure\([0-9]+, [0-9]+, [0-9]+\)' "$1" |
        sed -E 's/.*, ([0-9]+)\)$/\1/'
}
count() { grep -cE "$2" "$1"; }
[ -n "$WAYLAND_DISPLAY" ] || { bad "$COMP did not start"; cat "$RT/compositor.log"; exit 1; }
echo "compositor: $COMP"
# Notify through gdbus (no notify-send needed): app, summary, body[, urgency byte]
notify() {
    h='@a{sv} {}'; [ -n "${4:-}" ] && h="{'urgency': <byte $4>}"
    gdbus call --session -d org.freedesktop.Notifications -o /org/freedesktop/Notifications \
        -m org.freedesktop.Notifications.Notify -- "$1" 0 "" "$2" "$3" "@as []" "$h" -1 >/dev/null || echo "notify failed: $1" >&2
}
CLI="$B/toasts/taos-toasts"
"$B/notifyd/taos-notifyd" >"$RT/notifyd.log" 2>&1 & ND=$!
sleep 1
WAYLAND_DEBUG=1 "$CLI" >"$RT/toasts.log" 2>&1 & TS=$!
sleep 2
gdbus call --session -d org.freedesktop.Notifications -o /org/freedesktop/Notifications \
    -m org.freedesktop.Notifications.GetCapabilities | grep -q inline-reply && ok "taos-toasts registered as the presenter" || bad "taos-toasts did not register"
"$CLI" set timeout 2 >/dev/null
L=$RT/toasts.log
notify Terminal "Build finished" "0 errors"; sleep 0.8
[ "$(count "$L" get_layer_surface)" -eq 1 ] && ok "the first toast maps a layer surface" || bad "no layer surface for the first toast"
[ "$(heights "$L" | tail -n 1)" -gt 80 ] && ok "the surface is as tall as the stack ($(heights "$L" | tail -n 1))" || bad "surface height $(heights "$L" | tail -n 1)"
sleep 2.5
[ "$(count "$L" 'zwlr_layer_surface_v1#[0-9]+\.destroy')" -eq 1 ] && ok "the surface unmaps when the last toast expires" || bad "the surface stayed after expiry"
notify Mail "Invoice" "Due on the 30th"; sleep 0.8
[ "$(count "$L" get_layer_surface)" -eq 2 ] && ok "the next toast maps it again" || bad "no surface for the next toast"
"$CLI" set position bottom-left >/dev/null; sleep 0.6
grep -q 'set_anchor(6)' "$L" && ok "a live position change moves it (bottom left)" || bad "position change not applied"
"$CLI" set timeout 30 >/dev/null
for i in 1 2 3 4 5 6; do notify "App$i" "Note $i" "body $i"; done; sleep 1.2
# four one-row cards (60 each, 10 apart), the overflow line and the padding: 342
[ "$(heights "$L" | tail -n 1)" -gt 300 ] && ok "four cards and the overflow line ($(heights "$L" | tail -n 1))" || bad "stack height $(heights "$L" | tail -n 1)"
notify Backup "Disk almost full" "2 GB left" 2; sleep 0.8
if [ -n "${TOASTS_SHOT:-}" ]; then # optional picture of the whole output while the stack is up
    if [ "$COMP" = kwin ] && command -v spectacle >/dev/null 2>&1; then
        command -v kbuildsycoca6 >/dev/null 2>&1 && env -u LD_LIBRARY_PATH -u QT_PLUGIN_PATH kbuildsycoca6 --noincremental >/dev/null 2>&1
        env -u LD_LIBRARY_PATH -u QT_PLUGIN_PATH -u QML_IMPORT_PATH XDG_CURRENT_DESKTOP=KDE KDE_FULL_SESSION=true \
            spectacle -b -n -f -o "$TOASTS_SHOT" >"$RT/shot.log" 2>&1
    elif command -v grim >/dev/null 2>&1; then
        grim "$TOASTS_SHOT"
    fi
    [ -s "$TOASTS_SHOT" ] && ok "screenshot $TOASTS_SHOT" || echo "note: no screenshot ($(tail -n 1 "$RT/shot.log" 2>/dev/null))"
fi
grep -oE 'set_keyboard_interactivity\([0-9]\)' "$L" | grep -qv '(0)' && bad "asked for the keyboard with no reply open" \
    || ok "never takes the keyboard while no reply is open"
kill "$TS"; wait "$TS" 2>/dev/null
WAYLAND_DEBUG=1 "$CLI" >"$RT/toasts2.log" 2>&1 & TS=$!
sleep 1.5
L=$RT/toasts2.log
[ "$(count "$L" get_layer_surface)" -eq 1 ] && [ "$(heights "$L" | tail -n 1)" -gt 80 ] \
    && ok "a restarted taos-toasts maps the live set at once ($(heights "$L" | tail -n 1))" || bad "restart showed nothing"
kill -0 "$TS" 2>/dev/null && ok "taos-toasts is still running" || bad "taos-toasts exited"
if grep -hiE 'wl_display#1\.error|protocol error|could not load|failed to create' "$RT"/toasts*.log "$RT/compositor.log"; then
    bad "protocol or plugin errors above"
else
    ok "no protocol or plugin errors"
fi
echo "fails=$fails"
exit "$fails"
