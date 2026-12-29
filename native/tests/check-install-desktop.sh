#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# install-desktop.sh and install-update.sh on KWin: no compositor binary argument, no sway files, a
# static check of the KWin component instead of the old compositor config validation, and build
# directories with spaces in their names. Runs the real scripts into a fake root with fake binaries.
set -u
here=$(cd "$(dirname "$0")" && pwd)
native=$(cd "$here/.." && pwd)
installer=${TAOS_INSTALLER:-$native/install-desktop.sh}
updater=${TAOS_UPDATER:-$native/install-update.sh}
restart=${TAOS_RESTART:-$native/restart-desktop-pieces.sh}
. "$native/kwin/tests/lib.sh"

tmp=$(mktemp -d "${TMPDIR:-/tmp}/taos-install-desktop.XXXXXX")
trap '[ -n "${KEEP:-}" ] || rm -rf "$tmp"' EXIT
mkdir -p "$tmp/shell" "$tmp/apps with space" "$tmp/second apps" "$tmp/root/usr/bin"
# the pieces the installer needs; taos-overview and taos-frame (sway only) are deliberately not built
for p in taos-bar taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-notifyd taos-pilld taos-appgroups taos-overview-desktop taos-sound taos-saver-host taos-piece-host; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/shell/$p"; chmod 755 "$tmp/shell/$p"
done
for a in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/apps with space/$a"; chmod 755 "$tmp/apps with space/$a"
done
for a in taos-messages taos-projects taos-task taos-store taos-setup; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/second apps/$a"; chmod 755 "$tmp/second apps/$a"
done
printf '#!/bin/sh\nexit 0\n' >"$tmp/root/usr/bin/spectacle"; chmod 755 "$tmp/root/usr/bin/spectacle"

run_installer() { sh "$installer" --root "$tmp/root" --shell-build "$tmp/shell" "$@" >"$tmp/out" 2>&1; }

no_sway_argument_needed() {
    run_installer --apps-build "$tmp/apps with space" --apps-build "$tmp/apps with space" --apps-build "$tmp/second apps" || { cat "$tmp/out"; return 1; }
    [ -x "$tmp/root/opt/taos/shell/bin/taos-bar" ]
}
apps_build_dirs_with_spaces_are_whole() {
    # both directories, one with spaces in its name, supplied the apps; none was split into words
    for a in taos-dashboard taos-agents taos-messages taos-projects taos-task taos-store; do
        [ -x "$tmp/root/opt/taos/apps/bin/$a" ] || { echo "$a not installed"; cat "$tmp/out"; return 1; }
    done
    ! grep -q "^install-desktop: .* not found under" "$tmp/out"
}
taos_setup_is_installed() {
    # fix round item 3 (lead msg 10052): the first-run wizard ships with the desktop, or the
    # session's autostart gate (which finds taos-setup by name) never fires on a real install.
    [ -x "$tmp/root/opt/taos/apps/bin/taos-setup" ] || { echo "taos-setup not installed"; cat "$tmp/out"; return 1; }
    [ -x "$tmp/root/usr/local/bin/taos-setup" ] || { echo "taos-setup wrapper not installed"; return 1; }
    [ -f "$tmp/root/usr/local/share/applications/my.taos.setup.desktop" ] || { echo "taos-setup desktop entry not installed"; return 1; }
}
no_sway_files_are_installed() {
    [ ! -e "$tmp/root/etc/taos/sway.d" ] && [ ! -e "$tmp/root/etc/taos/sway" ] || { echo "sway files in the root"; return 1; }
    ! grep -q 'sway -C\|sway\.d\|validates with' "$tmp/out"
}
sway_only_pieces_are_not_started() {
    local line; line=$(grep -E '^TAOS_SHELL_COMPONENTS=' "$tmp/root/etc/taos/shell.env" | tail -n 1)
    case $line in *taos-overview*|*taos-frame*) echo "$line"; return 1 ;; esac
}
old_sway_argument_is_refused_with_a_reason() {
    sh "$installer" --root "$tmp/root" --sway /nonexistent --shell-build "$tmp/shell" --apps-build "$tmp/apps with space" --apps-build "$tmp/second apps" >"$tmp/out2" 2>&1 && return 1
    grep -qi 'sway' "$tmp/out2" && grep -qi 'removed\|no longer' "$tmp/out2"
}
a_failing_static_check_stops_the_install() {
    local r="$tmp/blocked"; mkdir -p "$r"
    printf '#!/bin/sh\necho "check-static: planted defect" >&2\nexit 1\n' >"$tmp/failing-check"
    TAOS_KWIN_CHECK="$tmp/failing-check" sh "$installer" --root "$r" --shell-build "$tmp/shell" --apps-build "$tmp/apps with space" --apps-build "$tmp/second apps" >"$tmp/out3" 2>&1 && return 1
    grep -q 'planted defect' "$tmp/out3" && [ ! -e "$r/opt/taos/shell/bin/taos-bar" ]
}
check_only_installs_nothing() {
    local r="$tmp/dry"; mkdir -p "$r/usr/bin"; cp "$tmp/root/usr/bin/spectacle" "$r/usr/bin/"
    sh "$installer" --root "$r" --shell-build "$tmp/shell" --apps-build "$tmp/apps with space" --apps-build "$tmp/second apps" --check-only >"$tmp/out4" 2>&1 || { cat "$tmp/out4"; return 1; }
    [ ! -e "$r/opt/taos/shell/bin/taos-bar" ] && grep -q 'check only' "$tmp/out4"
}
kwin_component_is_installed_and_reported() {
    [ -x "$tmp/root/opt/taos/kwin/bin/taos-kwin-session" ] && [ -f "$tmp/root/opt/taos/kwin/share/kwin-scripts/bridge.js" ]
}
the_screensaver_program_is_where_an_update_brings_it() {
    # an update takes /opt/taos/kwin from the session package alone: a program put there never reaches a desktop
    [ -x "$tmp/root/opt/taos/shell/bin/taos-saver-host" ] || { echo "taos-saver-host not installed"; cat "$tmp/out"; return 1; }
    [ ! -e "$tmp/root/opt/taos/kwin/bin/taos-saver-host" ] || { echo "taos-saver-host is in the KWin component"; return 1; }
    [ ! -e "$tmp/root/usr/local/bin/taos-saver-host" ] || { echo "taos-saver-host has a command for people"; return 1; }
}
the_wallpapers_host_is_where_an_update_brings_it() {
    [ -x "$tmp/root/opt/taos/shell/bin/taos-piece-host" ] || { echo "taos-piece-host not installed"; cat "$tmp/out"; return 1; }
    [ ! -e "$tmp/root/usr/local/bin/taos-piece-host" ] || { echo "taos-piece-host has a command for people"; return 1; }
    # the path the wallpaper looks for, from its own place
    grep -q '\.\./\.\./shell/bin/taos-piece-host' "$tmp/root/opt/taos/kwin/bin/taos-kwin-wallpaper"
}
overview_desktop_is_installed() {
    # the KWin profile starts it: a build that has it gets the binary and its wrapper
    [ -x "$tmp/root/opt/taos/shell/bin/taos-overview-desktop" ] || { echo "taos-overview-desktop not installed"; cat "$tmp/out"; return 1; }
    [ -x "$tmp/root/usr/local/bin/taos-overview-desktop" ] || { echo "taos-overview-desktop wrapper not installed"; return 1; }
}
system_sounds_are_installed() {
    # the volume sound needs the theme where the bar and Settings look for it (/usr/local/share, which the native
    # bundle carries), and the taos-sound command line beside the other pieces
    [ -x "$tmp/root/opt/taos/shell/bin/taos-sound" ] || { echo "taos-sound not installed"; cat "$tmp/out"; return 1; }
    [ -x "$tmp/root/usr/local/bin/taos-sound" ] || { echo "taos-sound wrapper not installed"; return 1; }
    local t="$tmp/root/usr/local/share/sounds/taos"
    [ -f "$t/index.theme" ] && [ -f "$t/stereo/audio-volume-change.wav" ] || { echo "the sound theme is not in $t"; return 1; }
    cmp -s "$native/shell/sounds/theme/taos/stereo/audio-volume-change.wav" "$t/stereo/audio-volume-change.wav"
}
update_script_dry_run_needs_no_sway() {
    local r="$tmp/upd"; mkdir -p "$r/usr/bin"; cp "$tmp/root/usr/bin/spectacle" "$r/usr/bin/"
    sh "$updater" --root "$r" --shell-build "$tmp/shell" --apps-build "$tmp/apps with space" --apps-build "$tmp/second apps" >"$tmp/out5" 2>&1 || { cat "$tmp/out5"; return 1; }
    [ -x "$r/opt/taos/shell/bin/taos-bar" ]
}
restart_script_does_not_need_sway() {
    ! grep -q 'SWAYSOCK\|swaymsg' "$restart"
}
apps_installer_keeps_directories_whole() {
    local r="$tmp/apps-only"
    sh "$native/apps/install-apps.sh" "$r/usr/local" --app-dir "$r/opt/taos/apps" --no-icon-cache \
        --bin-dir "$tmp/apps with space" --bin-dir "$tmp/second apps" >"$tmp/out6" 2>&1 || { cat "$tmp/out6"; return 1; }
    [ -x "$r/opt/taos/apps/bin/taos-dashboard" ] && [ -x "$r/opt/taos/apps/bin/taos-store" ]
}

check no_sway_argument_needed no_sway_argument_needed
check apps_build_dirs_with_spaces_are_whole apps_build_dirs_with_spaces_are_whole
check taos_setup_is_installed taos_setup_is_installed
check no_sway_files_are_installed no_sway_files_are_installed
check sway_only_pieces_are_not_started sway_only_pieces_are_not_started
check old_sway_argument_is_refused_with_a_reason old_sway_argument_is_refused_with_a_reason
check a_failing_static_check_stops_the_install a_failing_static_check_stops_the_install
check check_only_installs_nothing check_only_installs_nothing
check kwin_component_is_installed_and_reported kwin_component_is_installed_and_reported
check the_screensaver_program_is_where_an_update_brings_it the_screensaver_program_is_where_an_update_brings_it
check the_wallpapers_host_is_where_an_update_brings_it the_wallpapers_host_is_where_an_update_brings_it
check overview_desktop_is_installed overview_desktop_is_installed
check system_sounds_are_installed system_sounds_are_installed
check update_script_dry_run_needs_no_sway update_script_dry_run_needs_no_sway
check restart_script_does_not_need_sway restart_script_does_not_need_sway
check apps_installer_keeps_directories_whole apps_installer_keeps_directories_whole
finish
