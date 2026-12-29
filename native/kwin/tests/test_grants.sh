#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Grants rule (security): a restricted KWin interface is granted to one native binary at one absolute
# path, never to an interpreter. Includes the red proofs: a planted python grant must be refused.
set -u
. "$(dirname "$0")/lib.sh"
SCAN=$KWIN_DIR/tests/grants-scan.sh

plant() { # DIR EXEC-LINE
    mkdir -p "$1"
    printf '[Desktop Entry]\nName=x\nType=Application\n%s\nX-KDE-Wayland-Interfaces=zkde_screencast_unstable_v1\n' "$2" >"$1/x.desktop"
}

no_interpreter_is_granted() {
    "$SCAN" "$KWIN_DIR" || return 1
    # The scan is only meaningful when the tree really carries a grant (the Spectacle one).
    "$SCAN" "$KWIN_DIR" | grep -q ': [1-9][0-9]* grant file' || { echo "no grant file found under native/kwin"; return 1; }
}
planted_python_grant_is_refused() { local d; d=$(scratch); plant "$d" 'Exec=/usr/bin/python3 /tmp/x.py'; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
planted_env_grant_is_refused() { local d; d=$(scratch); plant "$d" 'Exec=/usr/bin/env python3 x.py'; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
planted_shell_grant_is_refused() { local d; d=$(scratch); plant "$d" 'Exec=/bin/sh -c foo'; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
planted_relative_grant_is_refused() { local d; d=$(scratch); plant "$d" 'Exec=spectacle'; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
absolute_native_grant_is_accepted() { local d; d=$(scratch); plant "$d" 'Exec=/usr/bin/spectacle -f'; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; return "$rc"; }

# Window management is a right over every window: it is held by the top bar (and, as before, Spectacle).
window_management_is_held_by_the_bar_alone() {
    local held
    held=$(cd "$KWIN_DIR/grants" && grep -lE '^X-KDE-Wayland-Interfaces=.*org_kde_plasma_window_management' -- *.desktop | sort | tr '\n' ' ')
    [ "$held" = "my.taos.bar.desktop org.kde.spectacle.desktop " ] || { echo "held by: $held"; return 1; }
    [ "$(grep -c '^Exec=' "$KWIN_DIR/grants/my.taos.bar.desktop")" = 1 ] &&
        grep -qx 'Exec=/opt/taos/shell/bin/taos-bar' "$KWIN_DIR/grants/my.taos.bar.desktop" &&
        grep -qx 'X-KDE-Wayland-Interfaces=org_kde_plasma_window_management' "$KWIN_DIR/grants/my.taos.bar.desktop" &&
        grep -q "grants/my.taos.bar.desktop	share/applications/my.taos.bar.desktop" "$KWIN_DIR/layout.tsv"
}
check window_management_is_held_by_the_bar_alone window_management_is_held_by_the_bar_alone
check no_interpreter_is_granted no_interpreter_is_granted
check planted_python_grant_is_refused planted_python_grant_is_refused
check planted_env_grant_is_refused planted_env_grant_is_refused
check planted_shell_grant_is_refused planted_shell_grant_is_refused
check planted_relative_grant_is_refused planted_relative_grant_is_refused
check absolute_native_grant_is_accepted absolute_native_grant_is_accepted
finish
