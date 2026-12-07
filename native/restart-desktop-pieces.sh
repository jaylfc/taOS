#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# restart-desktop-pieces.sh: pick up what install-desktop.sh installed, for the logged-in user, in the running
# session. Run it from a terminal inside the desktop session (it needs the session's WAYLAND_DISPLAY).
#
#   restart-desktop-pieces.sh [--reload]
#
# - restarts the shell components through `taos-shell-session stop` and `start`; the components come from the
#   KWin session's profile (/opt/taos/kwin/shell.env), which includes the window bridge (restarting it reloads its
#   KWin script) and the window session hook
# - never closes an app window and never kills anything by name or pattern: the session script stops
#   components by the pid files it wrote
# - never restarts KWin: KWin and its session script apply at the next sign-in
# - KWin is asked to reconfigure ONLY with --reload (a changed title bar or defaults file); reconfigure is safe
#   in a running session
set -u

reload=0
for a in "$@"; do
    case $a in
        --reload) reload=1 ;;
        -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
        *) echo "restart-desktop-pieces: unknown option $a" >&2; exit 2 ;;
    esac
done

die() { echo "restart-desktop-pieces: $*" >&2; exit 1; }
[ "$(id -u)" -ne 0 ] || die "run this as the logged-in user, not root"
[ -n "${WAYLAND_DISPLAY:-}" ] || die "no desktop session here (WAYLAND_DISPLAY is not set): run it from a terminal inside the desktop"

SESSION=$(command -v taos-shell-session) || die "taos-shell-session is not installed"
# the pieces the KWin session starts and the settings they were started with
TAOS_SHELL_ENV_FILE=${TAOS_SHELL_ENV_FILE:-/opt/taos/kwin/shell.env}
export TAOS_SHELL_ENV_FILE

echo "stopping the shell components"
"$SESSION" stop
echo "starting them"
# a new session of its own: the supervisors must outlive this terminal
if command -v setsid >/dev/null 2>&1; then
    setsid -f "$SESSION" start >/dev/null 2>&1 </dev/null
else
    nohup "$SESSION" start >/dev/null 2>&1 </dev/null &
fi
sleep 2
"$SESSION" status || true

if [ "$reload" -eq 1 ]; then
    echo "asking KWin to reconfigure"
    dbus-send --session --type=method_call --dest=org.kde.KWin /KWin org.kde.KWin.reconfigure \
        || echo "restart-desktop-pieces: KWin did not answer; nothing was reloaded" >&2
else
    echo "KWin was not reconfigured: a changed title bar or defaults file applies after --reload or the next sign-in"
fi
