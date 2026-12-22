#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Put the pairing dialog into a desktop that is running now, without signing out. The dialog is part of taos-bar,
# so one file changes: /opt/taos/shell/bin/taos-bar.
#
#   sudo native/kwin/install-pairing-dialog.sh <built taos-bar>    install it
#   sudo native/kwin/install-pairing-dialog.sh back                put the previous bar back
#
# Run it from the desktop user's own session. The new bar is checked against the installed Qt before anything is
# replaced. The running bar is stopped by its recorded pid and the session's supervisor starts the new one; if it
# does not stay up, the previous bar is put back. No other part of the desktop and no app window is touched.
set -eu

die() { echo "install-pairing-dialog: $*" >&2; exit 1; }
[ $# -eq 1 ] || die "usage: sudo $0 <built taos-bar> | back"
[ "$(id -u)" -eq 0 ] || die "run it with sudo"
user=${SUDO_USER:-}
[ -n "$user" ] && [ "$user" != root ] || die "run it with sudo from the desktop user's account, not as root itself"

here=$(cd "$(dirname "$0")" && pwd)
prefix=${TAOS_SHELL_PREFIX:-/opt/taos/shell}
runtime=${TAOS_PAIRING_RUNTIME_DIR:-/run/user/$(id -u "$user")}
bar=$prefix/bin/taos-bar
backup=$bar.before-pairing
mark=$bar.pairing-sha
staged=$bar.taos-new
pidfile=$runtime/taos-shell/taos-bar.pid

[ -f "$bar" ] || die "$bar is not there: no taOS desktop is installed"
sum() { sha256sum "$1" | cut -d' ' -f1; }

running_pid() { # the supervised bar's pid, only when that process really is this bar
    p=$(cat "$pidfile" 2>/dev/null) || return 1
    case $(readlink "/proc/$p/exe" 2>/dev/null) in
        "$bar"|"$bar (deleted)"|"$backup"|"$backup (deleted)") echo "$p" ;;
        *) return 1 ;;
    esac
}

restart_bar() { # succeeds when a new bar is running and is still there a few seconds later
    old=$(running_pid) || { echo "install-pairing-dialog: the bar is not running; the file takes effect when it starts"; return 0; }
    kill "$old"
    n=0
    while :; do
        n=$((n + 1))
        [ "$n" -le 60 ] || return 1
        sleep 0.5
        new=$(running_pid) || continue
        [ "$new" = "$old" ] || break
    done
    sleep 5
    [ "$(running_pid || true)" = "$new" ]
}

# True when only root or the calling user can have written it.
ours() {
    set -- $(stat -c '%u %a' "$1")
    { [ "$1" = 0 ] || [ "$1" = "$(id -u "$user")" ]; } && [ $((0$2 & 022)) -eq 0 ]
}

if [ "$1" = back ]; then
    [ -f "$backup" ] || die "there is no $backup: nothing to put back"
    [ "$(sum "$bar")" = "$(cat "$mark" 2>/dev/null)" ] \
        || die "$bar is not the bar this script installed (something updated it since): left as it is"
    mv -f "$backup" "$bar"
    rm -f "$mark"
    restart_bar || die "the previous bar is back in place but did not start; signing out and in starts it"
    echo "install-pairing-dialog: the previous bar is back."
    exit 0
fi

[ -f "$1" ] || die "$1 is not a file"
trap 'rm -f "$staged"' EXIT
# Read as the person, so that a link cannot hand out what only root may read.
runuser -u "$user" -- cat -- "$1" >"$staged" || die "$1 cannot be read by $user. Nothing was changed."
chmod 0755 "$staged"
# Point it at the installed Qt, never at a build directory.
if command -v readelf >/dev/null 2>&1 && ! readelf -d "$staged" | grep -q 'runpath: \[\$ORIGIN/../../qt/lib\]'; then
    command -v cmake >/dev/null 2>&1 || die "cmake is needed to point the new bar at the installed Qt. Nothing was changed."
    ours "$here/.." && ours "$here/../set-runpath.cmake" \
        || die "$here/../set-runpath.cmake can be changed by another account: not run. Nothing was changed."
    cmake "-DFILE=$staged" '-DRPATH=$ORIGIN/../../qt/lib' -DREQUIRE=1 -P "$here/../set-runpath.cmake" >/dev/null \
        || die "could not set the library path of the new bar. Nothing was changed."
fi
libs=$(runuser -u "$user" -- env -u LD_LIBRARY_PATH ldd -r "$staged" 2>&1) || die "the new bar is not a program for this machine. Nothing was changed."
if printf '%s\n' "$libs" | grep -E 'not found|undefined symbol'; then
    die "the new bar does not fit the installed Qt (above). Build it against the same Qt. Nothing was changed."
fi
runuser -u "$user" -- env -u LD_LIBRARY_PATH "$staged" --version >/dev/null || die "the new bar does not start. Nothing was changed."

# Keep the bar from before this script, also when it is run again with a newer build.
if [ ! -f "$backup" ] || { [ "$(sum "$bar")" != "$(cat "$mark" 2>/dev/null)" ] && [ "$(sum "$bar")" != "$(sum "$staged")" ]; }; then
    cp -p "$bar" "$backup"
fi
sum "$staged" >"$mark"
mv -f "$staged" "$bar"

if ! restart_bar; then
    cp -p "$backup" "$staged"
    mv -f "$staged" "$bar"
    restart_bar || true
    die "the new bar did not stay up: the previous one is back. See the session log."
fi
echo "install-pairing-dialog: done. A small device that asks to pair now shows its code on this screen."
echo "install-pairing-dialog: to undo: sudo $0 back"
