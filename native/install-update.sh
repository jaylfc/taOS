#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# install-update.sh: update a RUNNING taOS desktop from build directories. Run by the person who administers the
# machine, with sudo. It is install-desktop.sh (staged in a temporary copy, the KWin component checked statically
# before anything is touched, timestamped backups, a rollback script, themes with their wallpapers and bundled
# fonts, fontconfig drop-in, the KWin session files, shell pieces, apps) plus a report at the end that says exactly
# what each change needs: a restart of the shell pieces, a KWin reconfigure, the next sign-in, or nothing.
#
#   sudo native/install-update.sh --shell-build DIR --apps-build DIR [--apps-build DIR]... [--apps-lib DIR]... \
#        [--root DIR] [--check-only] [--restart-pieces] [--reload]
#
#   --check-only      stage and check, install nothing (the report is not printed: nothing changed)
#   --root DIR        update a copy of the system directories instead of / (a dry run; no sudo needed)
#   --restart-pieces  AFTER a successful install, restart the shell pieces as the logged-in user
#                     (native/restart-desktop-pieces.sh: no window is closed). Without this flag nothing is restarted.
#   --reload          with --restart-pieces: also ask KWin to reconfigure (a changed title bar or defaults file).
#                     Never done otherwise. KWin itself is never restarted.
#   -h, --help        this text
#
# Without --restart-pieces and --reload this script restarts and reloads NOTHING; it only installs and reports.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
restart=0
reload=0
pass_args=""
add() { for a in "$@"; do pass_args="$pass_args '$(printf %s "$a" | sed "s/'/'\\''/g")'"; done; }
root=""
while [ $# -gt 0 ]; do
    case $1 in
        --sway|--validate-with) echo "install-update: $1 is removed: the desktop runs on KWin, there is no compositor to name" >&2; exit 2 ;;
        --root) root=${2:?}; add --root "$2"; shift 2 ;;
        --restart-pieces) restart=1; shift ;;
        --reload) reload=1; shift ;;
        --shell-build|--apps-build|--apps-lib) add "$1" "${2:?}"; shift 2 ;;
        --check-only) add --check-only; shift ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "install-update: unknown option $1" >&2; exit 2 ;;
    esac
done
[ "$reload" -eq 0 ] || [ "$restart" -eq 1 ] || { echo "install-update: --reload goes with --restart-pieces" >&2; exit 2; }
[ -z "$root" ] || { [ "$restart" -eq 0 ] || { echo "install-update: --restart-pieces does not combine with --root (a dry run)" >&2; exit 2; }; }

eval "set -- $pass_args"
sh "$here/install-desktop.sh" "$@"

if [ "$restart" -eq 1 ]; then
    user=${SUDO_USER:-}
    [ -n "$user" ] && [ "$user" != root ] || { echo "install-update: --restart-pieces needs to know the logged-in user (run it with sudo)" >&2; exit 1; }
    uid=$(id -u "$user")
    rt=/run/user/$uid
    sock=$(ls "$rt"/wayland-[0-9]* 2>/dev/null | grep -v '\.lock$' | head -n 1 || true)
    [ -n "$sock" ] || { echo "install-update: no running desktop session for $user; installed, not restarted" >&2; exit 1; }
    echo "restarting the shell pieces for $user (--restart-pieces)"
    flag=""
    [ "$reload" -eq 0 ] || flag="--reload"
    # shellcheck disable=SC2086
    runuser -u "$user" -- env XDG_RUNTIME_DIR="$rt" WAYLAND_DISPLAY="$(basename "$sock")" sh "$here/restart-desktop-pieces.sh" $flag
fi
