#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Put the window rule (a new window fits the usable area) into a desktop that is running now, without signing out.
#
#   sudo native/kwin/install-window-fit.sh         install it
#   sudo native/kwin/install-window-fit.sh back    put the previous window bridge back and remove the rule
#
# Run it from the desktop user's own session. As root it only changes two files under /opt/taos/kwin. Everything
# that talks to the session runs as that user: the running window bridge is stopped by its recorded pid and the
# session's supervisor starts it again, with the environment it had before. App windows are not touched.
set -eu

die() { echo "install-window-fit: $*" >&2; exit 1; }
mode=${1:-install}
case $mode in install|back) ;; *) die "usage: sudo $0 [back]" ;; esac
[ "$(id -u)" -eq 0 ] || die "run it with sudo"
user=${SUDO_USER:-}
[ -n "$user" ] && [ "$user" != root ] || die "run it with sudo from the desktop user's account, not as root itself"

here=$(cd "$(dirname "$0")" && pwd)
prefix=${TAOS_KWIN_PREFIX:-/opt/taos/kwin}
runtime=${TAOS_WINDOW_FIT_RUNTIME_DIR:-/run/user/$(id -u "$user")}
daemon=$prefix/bin/taos-kwin-bridge
rule=$prefix/share/kwin-scripts/window-fit.js
backup=$daemon.before-window-fit
pidfile=$runtime/taos-shell/taos-kwin-bridge.pid

# Everything that can stop us is checked before anything is changed.
[ -f "$daemon" ] || die "$daemon is not there: no KWin desktop is installed"
entry=$prefix/session-bin/taos-kwin-bridge
[ -L "$entry" ] || die "$entry is not a link to the bridge, so the session would not run the new one. Nothing was changed."
if [ "$mode" = install ]; then
    [ -f "$here/bridge/window-fit.js" ] && [ -f "$here/bridge/taos-kwin-bridge" ] \
        && [ -f "$here/bridge/taos_window_location.py" ] || die "run it from a checkout of taOS"
else
    [ -f "$backup" ] || die "there is no $backup: nothing to put back"
fi
pid=$(cat "$pidfile" 2>/dev/null) || die "the window bridge is not running in $user's session. Nothing was changed."
tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null | grep -q 'taos-kwin-bridge daemon' \
    || die "the window bridge is not running in $user's session. Nothing was changed."

# How to reach the user's session: what the running bridge was given, else the user bus of the login.
# shellcheck disable=SC2016
session_bus='
    bus=$(tr "\0" "\n" <"/proc/$(cat "$pidfile")/environ" | sed -n "s/^DBUS_SESSION_BUS_ADDRESS=//p")
    export XDG_RUNTIME_DIR="$runtime" DBUS_SESSION_BUS_ADDRESS="${bus:-unix:path=$runtime/bus}"
'
# One harmless call as the user: if their session cannot be reached, nothing is changed.
runuser -u "$user" -- env pidfile="$pidfile" runtime="$runtime" sh -ec "$session_bus"'
    dbus-send --session --print-reply --dest=org.kde.KWin /Scripting org.kde.kwin.Scripting.isScriptLoaded \
        string:taos-bridge >/dev/null' \
    || die "cannot reach KWin in $user's session. Nothing was changed."

# What runs as the desktop user. Their session is reached as the running bridge reaches it, else on the user bus.
user_part=$(cat <<'USER_PART'
set -eu
mode=$1
pid=$(cat "$pidfile")
bus=$(tr '\0' '\n' <"/proc/$pid/environ" | sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p')
export XDG_RUNTIME_DIR="$runtime" DBUS_SESSION_BUS_ADDRESS="${bus:-unix:path=$runtime/bus}"
scripting() {
    dbus-send --session --print-reply --dest=org.kde.KWin /Scripting "org.kde.kwin.Scripting.$1" "string:$2"
}
if [ "$mode" = check ]; then
    scripting isScriptLoaded taos-bridge >/dev/null
    exit
fi
# both of ours go, so that the bridge that starts next loads into a clean KWin
scripting unloadScript taos-window-fit >/dev/null
scripting unloadScript taos-bridge >/dev/null
kill "$pid"
n=0
while :; do
    n=$((n + 1))
    [ "$n" -le 120 ] || { echo "install-window-fit: the window bridge did not come back" >&2; exit 1; }
    sleep 0.5
    new=$(cat "$pidfile" 2>/dev/null) || continue
    [ "$new" != "$pid" ] || continue
    # an empty list has no "focused": the window script has reported
    dbus-send --session --print-reply --dest=org.taos.KWinBridge /org/taos/KWinBridge org.taos.KWinBridge.Get \
        2>/dev/null | grep -q '"focused"' && break
done
if [ "$mode" = install ]; then
    n=0
    until scripting isScriptLoaded taos-window-fit | grep -q 'boolean true'; do
        n=$((n + 1))
        [ "$n" -le 20 ] || { echo "install-window-fit: the window bridge is back but the rule did not load" >&2; exit 1; }
        sleep 0.5
    done
fi
USER_PART
)
as_user() { runuser -u "$user" -- env pidfile="$pidfile" runtime="$runtime" sh -c "$user_part" sh "$1"; }

# One harmless call first: if their session cannot be reached, nothing is changed.
as_user check || die "cannot reach KWin in $user's session. Nothing was changed."

# put MODE SOURCE TARGET: written next to its place and renamed into it
put() { cp "$2" "$3.taos-new"; chmod "$1" "$3.taos-new"; mv -f "$3.taos-new" "$3"; }

if [ "$mode" = install ]; then
    # run twice, the backup stays the one from before the first run
    cmp -s "$here/bridge/taos-kwin-bridge" "$daemon" || cp -p "$daemon" "$backup"
    put 644 "$here/bridge/window-fit.js" "$rule"
    # the module the new bridge reads window locations with: without it every location is unknown
    mkdir -p "$prefix/lib"
    put 644 "$here/bridge/taos_window_location.py" "$prefix/lib/taos_window_location.py"
    put 755 "$here/bridge/taos-kwin-bridge" "$daemon"
else
    mv -f "$backup" "$daemon"
    rm -f "$rule" "$prefix/lib/taos_window_location.py"
fi

as_user "$mode" || die "the files are changed but the running bridge was not restarted properly. Signing out and in \
applies them, and 'sudo $0 back' undoes them."

if [ "$mode" = install ]; then
    echo "install-window-fit: done. Windows opened from now on fit the screen; open ones are left as they are."
    echo "install-window-fit: to undo: sudo $0 back"
else
    echo "install-window-fit: the previous window bridge is back and the rule is removed."
fi
