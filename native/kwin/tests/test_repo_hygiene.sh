#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# What may not be in native/kwin: compiled binaries (taos-kwin-swaybg is built from its recipe),
# editing backups and caches, and private data (home paths, addresses, host names, personal names).
set -u
. "$(dirname "$0")/lib.sh"
SCAN=$KWIN_DIR/tests/hygiene-scan.sh

tree_is_present() { [ -f "$KWIN_DIR/session/taos-kwin-session" ] && [ -f "$KWIN_DIR/layout.tsv" ]; }
tree_is_clean() { "$SCAN" "$KWIN_DIR"; }
swaybg_has_recipe_not_binary() {
    [ -f "$KWIN_DIR/swaybg/build.sh" ] && [ -f "$KWIN_DIR/swaybg/taos-swaybg-namespace.patch" ] && [ -f "$KWIN_DIR/swaybg/LICENSE" ] \
        && [ ! -e "$KWIN_DIR/swaybg/taos-kwin-swaybg" ] && ! find "$KWIN_DIR" -name 'taos-kwin-swaybg' -type f | grep -q .
}
planted_elf_is_refused() { local d; d=$(scratch); cp /bin/true "$d/prog"; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
planted_home_path_is_refused() { local d; d=$(scratch); printf 'x=/home/%s/y\n' someone >"$d/f"; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
planted_address_is_refused() { local d; d=$(scratch); printf 'host 10.1.2.3\n' >"$d/f"; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }
planted_backup_is_refused() { local d; d=$(scratch); : >"$d/session.bak-20261206"; "$SCAN" "$d"; local rc=$?; rm -rf "$d"; [ "$rc" -ne 0 ]; }

check tree_is_present tree_is_present
check tree_is_clean tree_is_clean
check swaybg_has_recipe_not_binary swaybg_has_recipe_not_binary
check planted_elf_is_refused planted_elf_is_refused
check planted_home_path_is_refused planted_home_path_is_refused
check planted_address_is_refused planted_address_is_refused
check planted_backup_is_refused planted_backup_is_refused
finish
