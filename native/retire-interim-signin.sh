#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# retire-interim-signin.sh: hand the desktop sign-in over from the interim service to the installed one, then remove the
# interim copy (/opt/taos/apps/lib/sso-20261203 and the transient user unit taos-session-interim). A separate step, run after
# the update is installed and the pieces restarted:
#
#   sudo native/retire-interim-signin.sh --user NAME [--root DIR] [--dry-run]
#
# Two services must never hold the sign-in at once, and `taos-session acquire` cannot be used as a probe while the interim
# one holds the session (a fresh process finds a session it does not own and refuses). So the handover is real:
#   1. the interim unit's command is recorded (so it can be put back);
#   2. the interim unit is stopped;
#   3. the installed, supervised sign-in is started (taos-shell-session start, inside the person's compositor);
#   4. within 30 s `taos-session status` must report a session;
#   5. if it does not: the new service is stopped by its recorded pid and the interim unit is started again from its
#      recorded command; nothing is removed and the exit status is 1.
# Only after step 4 passes is the directory removed.
set -eu
root=""; user=""; dry=0
while [ $# -gt 0 ]; do
    case $1 in
        --user) user=${2:?}; shift 2 ;;
        --root) root=${2:?}; shift 2 ;;
        --dry-run) dry=1; shift ;;
        -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
        *) echo "retire-interim-signin: unknown option $1" >&2; exit 2 ;;
    esac
done
[ -n "$user" ] || { echo "retire-interim-signin: --user NAME (the logged-in person) is required" >&2; exit 2; }
tool=${TAOS_SESSION_BIN:-$root/usr/local/bin/taos-session}
dir=$root/opt/taos/apps/lib/sso-20261203
systemctl_bin=${TAOS_RETIRE_SYSTEMCTL:-systemctl}
sdrun_bin=${TAOS_RETIRE_SYSTEMD_RUN:-systemd-run}
unit=taos-session-interim.service
[ -x "$tool" ] || { echo "retire-interim-signin: $tool is not installed" >&2; exit 1; }
uid=$(id -u "$user")
state=${TAOS_RETIRE_STATE_DIR:-/run/user/$uid/taos-shell}
as_user() { # run a command as the person with their runtime directory (the user manager and the pieces live there)
    if [ "$(id -u)" -eq 0 ] && [ "$user" != root ]; then
        runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$uid" "$@"
    else
        env XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$uid}" "$@"
    fi
}
status_ok() { as_user env -i HOME="${HOME:-/}" XDG_RUNTIME_DIR="/run/user/$uid" PATH=/usr/bin:/bin "$tool" status >/dev/null 2>&1; }
unit_active() { as_user "$systemctl_bin" --user is-active --quiet "$unit" 2>/dev/null; }

start_new() { # the installed sign-in, started in the person's compositor (their WAYLAND_DISPLAY and D-Bus exist there)
    if [ -n "${TAOS_RETIRE_START_CMD:-}" ]; then as_user sh -c "$TAOS_RETIRE_START_CMD"; return; fi
    sock=$(ls "/run/user/$uid"/sway-ipc."$uid".*.sock 2>/dev/null | head -n 1 || true)
    [ -n "$sock" ] || { echo "retire-interim-signin: no running sway session for $user" >&2; return 1; }
    shs=$root/usr/local/bin/taos-shell-session
    as_user env SWAYSOCK="$sock" swaymsg -q exec -- "$shs" start
}
stop_new() { # the supervisor of the installed sign-in, by its recorded pid, only if that pid really is that supervisor
    pf=$state/supervisor-taos-session.pid
    [ -r "$pf" ] || return 0
    pid=$(head -n 1 "$pf")
    case $pid in ''|*[!0-9]*) return 0 ;; esac
    if tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null | grep -q '_supervise taos-session'; then kill "$pid" 2>/dev/null || true; fi
}

if ! unit_active; then
    echo "the interim sign-in unit is not running: nothing to hand over"
    status_ok || { echo "retire-interim-signin: and the installed taos-session reports no session; nothing was removed" >&2; exit 1; }
    [ "$dry" -eq 0 ] || { echo "dry run: would remove $dir"; exit 0; }
    rm -rf "$dir"; echo "removed $dir"; exit 0
fi
# 1. what the interim unit runs, so it can be put back
exec_line=$(as_user "$systemctl_bin" --user show -p ExecStart --value "$unit" 2>/dev/null || true)
argv=$(printf '%s\n' "$exec_line" | sed -n 's/.*argv\[\]=\([^;]*\) *;.*/\1/p' | head -n 1)
[ -n "$argv" ] || { echo "retire-interim-signin: cannot read the command of $unit, so it could not be put back; nothing was changed" >&2; exit 1; }
[ "$dry" -eq 0 ] || { echo "dry run: would hand the sign-in from $unit ($argv) to the installed one, then remove $dir"; exit 0; }
# 2. stop the interim one, 3. start the installed one
as_user "$systemctl_bin" --user stop "$unit"
echo "stopped $unit"
start_new || echo "retire-interim-signin: the installed sign-in could not be started" >&2
# 4. it must report a session
n=0
while [ "$n" -lt "${TAOS_RETIRE_WAIT:-30}" ]; do
    if status_ok; then
        rm -rf "$dir"
        echo "the installed taos-session holds the session; removed $dir"
        exit 0
    fi
    sleep 1; n=$((n + 1))
done
# 5. put the interim one back
echo "retire-interim-signin: the installed taos-session did not report a session within 30 s; putting the interim sign-in back" >&2
stop_new
# shellcheck disable=SC2086
as_user "$sdrun_bin" --user --unit=taos-session-interim $argv >/dev/null 2>&1 || echo "retire-interim-signin: could not restart the interim unit: run: systemd-run --user --unit=taos-session-interim $argv" >&2
exit 1
