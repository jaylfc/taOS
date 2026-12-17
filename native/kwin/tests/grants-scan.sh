#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# grants-scan.sh DIR: list every desktop file under DIR that asks KWin for a restricted interface
# (X-KDE-Wayland-Interfaces or X-KDE-DBUS-Restricted-Interfaces) and fail when any Exec= line in it
# runs a shell, an interpreter, env or a relative path. KWin matches the running binary's real path,
# so a grant to an interpreter would grant every script that interpreter ever runs.
set -u
dir=${1:?usage: grants-scan.sh DIR}
bad=0
count=0
while IFS= read -r -d '' f; do
    grep -qE '^X-KDE-(Wayland-Interfaces|DBUS-Restricted-Interfaces)=' "$f" || continue
    count=$((count + 1))
    while IFS= read -r line; do
        cmd=${line#Exec=}
        first=${cmd%% *}
        case $first in
            /*) ;;
            *) echo "$f: Exec is not an absolute path: $first"; bad=1; continue ;;
        esac
        case $(basename "$first") in
            sh|bash|dash|zsh|ksh|fish|env|python|python3|python3.*|perl|ruby|node|nodejs|deno|bun|lua|php|java|pwsh|busybox|xargs|sudo|doas|flatpak|snap)
                echo "$f: Exec runs an interpreter or launcher: $first"; bad=1 ;;
        esac
    done < <(grep -E '^Exec=' "$f")
done < <(find "$dir" -name '*.desktop' -print0)
echo "grants-scan: $count grant file(s) under $dir"
exit "$bad"
