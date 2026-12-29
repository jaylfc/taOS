#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# The static check the desktop installer runs in place of the old compositor config validation:
# the profile parses, the key table has no duplicate keys, every grant's Exec exists, and every
# component the shell list names is a piece the installer installs. With red proofs: each defect,
# planted in a copy of the tree, is refused.
set -u
. "$(dirname "$0")/lib.sh"
CHECK=$KWIN_DIR/check-static.sh

fake_root() { # DIR: a root that has the grant's program
    mkdir -p "$1/usr/bin"
    printf '#!/bin/sh\n' >"$1/usr/bin/spectacle"
    chmod 755 "$1/usr/bin/spectacle"
}
tree_copy() { local d; d=$(scratch); cp -a "$KWIN_DIR" "$d/kwin"; echo "$d"; }

real_tree_passes() {
    local r; r=$(scratch); fake_root "$r"
    "$CHECK" --root "$r"; local rc=$?; rm -rf "$r"; return "$rc"
}
duplicate_key_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    printf 'Window Close=Alt+F4,none,Close\n' >>"$t/kwin/profiles/desktop/kglobalshortcutsrc"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$KWIN_DIR/../install-desktop.sh"; local rc=$?; rm -rf "$r" "$t"; [ "$rc" -ne 0 ]
}
key_before_any_group_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    printf 'Stray=1\n[Windows]\nA=1\n' >"$t/kwin/profiles/desktop/kxkbrc"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$KWIN_DIR/../install-desktop.sh"; local rc=$?; rm -rf "$r" "$t"; [ "$rc" -ne 0 ]
}
# The screensaver's program is put into /opt/taos/shell/bin by the installer itself: the grant is accepted without it
# in the root, and refused when the installer no longer lists it.
grant_of_an_unlisted_inner_program_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    sed 's/^inner_pieces=.*/inner_pieces=""/' "$KWIN_DIR/../install-desktop.sh" >"$t/install-desktop.sh"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$t/install-desktop.sh"; local rc=$?; rm -rf "$r" "$t"; [ "$rc" -ne 0 ]
}
# The same for a shell piece: the top bar.
grant_of_an_unlisted_piece_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    sed 's/^pieces="taos-bar /pieces="/' "$KWIN_DIR/../install-desktop.sh" >"$t/install-desktop.sh"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$t/install-desktop.sh" 2>&1 | grep -q 'my.taos.bar.desktop'
    local rc=$?; rm -rf "$r" "$t"; return "$rc"
}
# A grant whose program the distribution provides (declared in
# grants/distribution-deps.list) need not exist in the staging root: KWin and
# Spectacle come from Debian on the target, not from the bundle. This is the
# exact refusal the native-bundle job hit (run 48319074659): the staging root
# has no /usr/bin/spectacle, and the check must accept the grant anyway.
declared_grant_program_need_not_exist_in_root() {
    local r; r=$(scratch); mkdir -p "$r/usr/bin"   # no spectacle in this root
    "$CHECK" --root "$r"; local rc=$?; rm -rf "$r"; [ "$rc" -eq 0 ]
}
# A program neither shipped in the bundle nor declared is still refused, even
# when a declared list exists: the list's CONTENT is what vouches, not its
# presence. Guards against a "list exists, skip the check" implementation.
undeclared_program_is_refused_when_a_list_exists() {
    local r t out; r=$(scratch); t=$(tree_copy); mkdir -p "$r/usr/bin"
    printf '[Desktop Entry]\nName=x\nType=Application\nExec=/usr/bin/taos-no-such-grant\nX-KDE-Wayland-Interfaces=zkde_screencast_unstable_v1\n' >"$t/kwin/grants/x.desktop"
    out=$("$CHECK" --root "$r" --tree "$t/kwin" --installer "$KWIN_DIR/../install-desktop.sh" 2>&1); local rc=$?
    rm -rf "$r" "$t"
    [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'taos-no-such-grant'
}
# A grant whose Exec is not an absolute path is still refused.
non_absolute_grant_exec_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    printf '[Desktop Entry]\nName=x\nType=Application\nExec=spectacle\nX-KDE-Wayland-Interfaces=zkde_screencast_unstable_v1\n' >"$t/kwin/grants/x.desktop"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$KWIN_DIR/../install-desktop.sh"; local rc=$?
    rm -rf "$r" "$t"; [ "$rc" -ne 0 ]
}
unknown_shell_component_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    sed -i 's/^TAOS_SHELL_COMPONENTS="/TAOS_SHELL_COMPONENTS="taos-no-such-piece /' "$t/kwin/profiles/desktop/shell.env"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$KWIN_DIR/../install-desktop.sh"; local rc=$?; rm -rf "$r" "$t"; [ "$rc" -ne 0 ]
}
layout_file_missing_from_tree_is_refused() {
    local r t; r=$(scratch); fake_root "$r"; t=$(tree_copy)
    rm "$t/kwin/bridge/bridge.js"
    "$CHECK" --root "$r" --tree "$t/kwin" --installer "$KWIN_DIR/../install-desktop.sh"; local rc=$?; rm -rf "$r" "$t"; [ "$rc" -ne 0 ]
}
touches_nothing() {
    local r before after; r=$(scratch); fake_root "$r"
    before=$(find "$r" | sort | tr '\n' ' ')
    "$CHECK" --root "$r" >/dev/null; after=$(find "$r" | sort | tr '\n' ' ')
    rm -rf "$r"; [ "$before" = "$after" ]
}

check real_tree_passes real_tree_passes
check duplicate_key_is_refused duplicate_key_is_refused
check key_before_any_group_is_refused key_before_any_group_is_refused
check declared_grant_program_need_not_exist_in_root declared_grant_program_need_not_exist_in_root
check undeclared_program_is_refused_when_a_list_exists undeclared_program_is_refused_when_a_list_exists
check non_absolute_grant_exec_is_refused non_absolute_grant_exec_is_refused
check unknown_shell_component_is_refused unknown_shell_component_is_refused
check layout_file_missing_from_tree_is_refused layout_file_missing_from_tree_is_refused
check grant_of_an_unlisted_inner_program_is_refused grant_of_an_unlisted_inner_program_is_refused
check grant_of_an_unlisted_piece_is_refused grant_of_an_unlisted_piece_is_refused
check touches_nothing touches_nothing
finish
