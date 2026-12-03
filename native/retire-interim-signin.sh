#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# retire-interim-signin.sh: remove the interim sign-in (a copy of libtaosqt in /opt/taos/apps/lib/sso-20261203 and the
# transient user unit taos-session-interim) AFTER the installed taos-session has proved it works. Run it separately, as root,
# once the desktop update is installed:
#
#   sudo native/retire-interim-signin.sh --user NAME [--root DIR] [--dry-run]
#
# It first runs the INSTALLED taos-session as that user with an empty library environment: `acquire` must succeed (exit 0)
# and `status` must report a session (exit 0). Only then is the unit stopped and the directory removed. If either fails
# nothing is touched and the exit status is 1: the interim sign-in keeps working.
set -eu
root=""; user=""; dry=0
while [ $# -gt 0 ]; do
    case $1 in
        --user) user=${2:?}; shift 2 ;;
        --root) root=${2:?}; shift 2 ;;
        --dry-run) dry=1; shift ;;
        -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
        *) echo "retire-interim-signin: unknown option $1" >&2; exit 2 ;;
    esac
done
[ -n "$user" ] || { echo "retire-interim-signin: --user NAME (the logged-in person) is required" >&2; exit 2; }
tool=${TAOS_SESSION_BIN:-$root/usr/local/bin/taos-session}
dir=$root/opt/taos/apps/lib/sso-20261203
[ -x "$tool" ] || { echo "retire-interim-signin: $tool is not installed" >&2; exit 1; }
uid=$(id -u "$user")
run() { # run <args>: the installed taos-session as the person, with nothing inherited that could help it load
    if [ "$(id -u)" -eq 0 ] && [ "$user" != root ]; then
        runuser -u "$user" -- env -i HOME="$(getent passwd "$user" | cut -d: -f6)" XDG_RUNTIME_DIR="/run/user/$uid" PATH=/usr/bin:/bin "$tool" "$@"
    else
        env -i HOME="$HOME" XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$uid}" PATH=/usr/bin:/bin "$tool" "$@"
    fi
}
run acquire || { echo "retire-interim-signin: the installed taos-session could not acquire a session; the interim sign-in is kept" >&2; exit 1; }
run status || { echo "retire-interim-signin: the installed taos-session reports no session; the interim sign-in is kept" >&2; exit 1; }
echo "the installed taos-session acquired and reports a session"
[ "$dry" -eq 0 ] || { echo "dry run: would stop taos-session-interim.service and remove $dir"; exit 0; }
if [ -z "$root" ] && [ "$(id -u)" -eq 0 ] && [ "$user" != root ]; then
    runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user stop taos-session-interim.service 2>/dev/null \
        && echo "stopped taos-session-interim.service" || echo "taos-session-interim.service was not running"
fi
rm -rf "$dir"
echo "removed $dir"
