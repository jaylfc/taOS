#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# install-desktop.sh: install the native taOS desktop (shell pieces, apps, themes, sway snippets) from build
# directories. Run by root. Idempotent. Staged: everything is checked in a temporary copy first and nothing on
# the system is touched until the checks pass. It never restarts or reloads anything; restart the session
# pieces afterwards with native/restart-desktop-pieces.sh (as the logged-in user).
#
#   install-desktop.sh --sway /opt/taos/compositor/bin/sway \
#       --shell-build DIR --apps-build DIR [--apps-build DIR]... [--root DIR] [--check-only]
#
#   --sway PATH         the real compositor binary (swayfx); the complete config is validated with it
#                       (`sway -C`, headless, no display) before anything is installed
#   --validate-with PATH  a plain sway to validate with when --sway cannot start (swayfx needs a GPU even for -C)
#   --shell-build DIR   the native/shell build directory (bar, overview, dock, window, display, theme,
#                       launcher, search, taos-shell-session)
#   --apps-build DIR    a build directory with taos-* apps in it (repeatable: apps, settings, activity)
#   --apps-lib DIR      a directory of private shared libraries for the apps (libzim and libxapian for Survival Studio);
#                       its lib*.so* files are copied to /opt/taos/apps/lib (repeatable, optional)
#   --root DIR          install into DIR instead of / (a fake root for testing; the validation then reads
#                       DIR/etc/taos/sway/config). Without it the script must run as root.
#   --check-only        validate and stage, install nothing
#   --without-notifyd   remove taos-notifyd from the session components. Without either flag an install keeps
#                       whatever the person chose: it stays in TAOS_SHELL_COMPONENTS if it is already there
#   --with-notifyd      also start taos-notifyd (the notification server) with the session. Off by default: it has no
#                       popup yet, so it would take the notification bus name and show the person nothing
#
# What it installs (paths relative to the root):
#   /opt/taos/shell/bin/<piece>         the shell binaries and taos-shell-session, taos-window-session-hook
#   /usr/local/bin/<piece>              wrappers that source /etc/taos/shell.env and exec the real binary
#   /opt/taos/apps/bin + /usr/local/{bin,share}   the apps, through native/apps/install-apps.sh
#   /usr/share/taos/themes/<theme>/     the shipped themes
#   /etc/taos/sway.d/NN-*.conf          the sway snippets (swayfx layer_effects lines enabled; 05-session-env.conf
#                                       gives D-Bus activated services the Wayland session variables)
#   /etc/taos/sway/config               ONLY the line `$mod+space floating toggle` moves to `$mod+Shift+space`
#   /etc/taos/shell.env                 TAOS_SHELL_COMPONENTS="taos-bar taos-overview taos-dock taos-launcher taos-frame"
#                                       (add taos-notifyd with --with-notifyd; off by default until a popup exists)
# Backups, timestamped, in one tree of their own (<root>/opt/taos/backups/<stamp>/<path>): shell/bin, apps/bin and lib, the Qt
# runtime, sway.d and the edited files, the wrappers, desktop files, icons, the fontconfig drop-in and the shipped themes. The last lines
# printed are the rollback command.
set -eu
umask 022   # the pre-login greeter and every other user read what is installed here

here=$(cd "$(dirname "$0")" && pwd)
root=""
sway=""
sway_fallback=""
shell_build=""
apps_builds=""
apps_libs=""
check_only=0
with_notifyd=0   # 1 = add, 0 = leave as it is, -1 = remove
while [ $# -gt 0 ]; do
    case $1 in
        --root) root=${2:?}; shift 2 ;;
        --sway) sway=${2:?}; shift 2 ;;
        --validate-with) sway_fallback=${2:?}; shift 2 ;;
        --shell-build) shell_build=${2:?}; shift 2 ;;
        --apps-build) apps_builds="$apps_builds ${2:?}"; shift 2 ;;
        --apps-lib) apps_libs="$apps_libs ${2:?}"; shift 2 ;;
        --check-only) check_only=1; shift ;;
        --with-notifyd) with_notifyd=1; shift ;;
        --without-notifyd) with_notifyd=-1; shift ;;
        -h|--help) sed -n '2,37p' "$0"; exit 0 ;;
        *) echo "install-desktop: unknown option $1" >&2; exit 2 ;;
    esac
done
die() { echo "install-desktop: $*" >&2; exit 1; }
[ -n "$sway" ] || die "--sway <path to the compositor binary> is required"
[ -x "$sway" ] || die "$sway is not an executable"
[ -z "$sway_fallback" ] || [ -x "$sway_fallback" ] || die "$sway_fallback is not an executable"
[ -d "$shell_build" ] || die "--shell-build DIR is required"
[ -n "$apps_builds" ] || die "--apps-build DIR is required"
for d in $apps_builds; do [ -d "$d" ] || die "$d is not a directory"; done
if [ -z "$root" ] && [ "$(id -u)" -ne 0 ]; then die "run as root (or use --root DIR for a fake root)"; fi
if [ -n "$root" ]; then mkdir -p "$root"; root=$(cd "$root" && pwd); fi
shell_build=$(cd "$shell_build" && pwd)
stamp=$(date -u +%Y%m%d-%H%M%S)

R=$root
sway_conf=$R/etc/taos/sway/config
sway_d=$R/etc/taos/sway.d
shell_env=$R/etc/taos/shell.env
shell_bin=$R/opt/taos/shell/bin
apps_dir=$R/opt/taos/apps
themes_dir=$R/usr/share/taos/themes
local_bin=$R/usr/local/bin
components="taos-bar taos-overview taos-dock taos-launcher taos-frame"
# an update must never undo a person's choice: taos-notifyd stays in the line when it is already there
if [ "$with_notifyd" -eq 0 ] && [ -r "$shell_env" ] &&
    grep -E '^[[:space:]]*(export[[:space:]]+)?TAOS_SHELL_COMPONENTS=' "$shell_env" | tail -n 1 | grep -Eq '[" ]taos-notifyd([" ]|$)'; then
    with_notifyd=1
fi
[ "$with_notifyd" -ne 1 ] || components="$components taos-notifyd"
pieces="taos-bar taos-overview taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-frame taos-notifyd taos-appgroups"

stage=$(mktemp -d "${TMPDIR:-/tmp}/taos-install-stage.XXXXXX")
trap 'rm -rf "$stage"' EXIT
# the stage can be a RAM disk: it must hold the staged copy (binaries, the Qt runtime, a layout to check) with room to spare
stage_free_kb=$(df -Pk "$stage" | awk 'NR==2 {print $4}')
[ "${stage_free_kb:-0}" -ge 524288 ] || die "the staging directory ($stage) has only $((stage_free_kb / 1024)) MB free; set TMPDIR to a disk with 512 MB free"

# ---------------------------------------------------------------- stage: binaries
find_exe() { # <dir> <name>: an executable file called <name> anywhere under <dir>, not in CMakeFiles
    find "$1" -type f -name "$2" -perm -u+x -not -path '*/CMakeFiles/*' 2>/dev/null | head -n 1
}
mkdir -p "$stage/bin"
for p in $pieces; do
    f=$(find_exe "$shell_build" "$p")
    [ -n "$f" ] || die "$p not found under $shell_build (build the shell first)"
    cp "$f" "$stage/bin/$p"
done
cp "$here/shell/taos-shell-session" "$stage/bin/taos-shell-session"
cp "$here/shell/window/session/taos-window-session-hook" "$stage/bin/taos-window-session-hook"
chmod 0755 "$stage"/bin/*
for a in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages; do
    ok=0
    for d in $apps_builds; do [ -n "$(find_exe "$d" "$a")" ] && ok=1; done
    [ "$ok" -eq 1 ] || die "$a not found under:$apps_builds"
done


# ---------------------------------------------------------------- stage: the runtime the binaries need
# No installed binary may point into a build directory or the person's home. The build trees link the Qt runtime
# (and LayerShellQt, and the foundation library libtaosqt) by absolute build paths; here every such library is
# copied under the system tree and every installed binary gets a RUNPATH relative to itself:
#   /opt/taos/qt/{lib,plugins,qml}   Qt, LayerShellQt, icu and the plugins and QML modules the shell and apps load
#   /opt/taos/apps/lib               libtaosqt (and libzim, libxapian through --apps-lib)
# shell pieces: $ORIGIN/../../qt/lib; apps: $ORIGIN/../lib:$ORIGIN/../../qt/lib.
shell_runpath='$ORIGIN/../../qt/lib'
apps_runpath='$ORIGIN/../lib:$ORIGIN/../../qt/lib'
app_names="taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-store taos-survival taos-webapp taos-survival-cli taos-session"
is_elf() { [ "$(head -c 4 "$1" 2>/dev/null | od -An -tx1 | tr -d ' ')" = 7f454c46 ]; }
setrp() { # <elf> <runpath> [require]: a library or plugin that has no RUNPATH to rewrite is an error (require), never skipped
    cmake "-DFILE=$1" "-DRPATH=$2" ${3:+-DREQUIRE=1} -P "$here/set-runpath.cmake" >/dev/null || die "could not set the runpath of $1 (a file with no RUNPATH cannot be given one)"
}
greeter_smoke() { # <greeter binary> <qt dir> <log>: run the demo offscreen with an empty environment
    env -i HOME="$stage/gh" XDG_RUNTIME_DIR="$stage/gr" QT_QPA_PLATFORM=offscreen QT_PLUGIN_PATH="$2/plugins" \
        QML_IMPORT_PATH="$2/qml" QT_FORCE_STDERR_LOGGING=1 timeout 5 "$1" --demo >"$3" 2>&1 && return 1   # exiting is a failure
    [ "$?" -eq 124 ] || return 1
    ! grep -q -i -E 'is not installed|qml.*error|module .* not|cannot (assign|load)|failed to load|could not (load|find) the Qt platform plugin|ReferenceError|TypeError|plugin .* cannot' "$3"
}
rt=$stage/runtime
mkdir -p "$rt/qt/lib" "$rt/qt/plugins" "$rt/qt/qml" "$rt/apps-lib"
: >"$rt/elves"
for f in "$stage"/bin/*; do is_elf "$f" && echo "$f" >>"$rt/elves"; done
for a in $app_names; do
    for d in $apps_builds; do
        f=$(find_exe "$d" "$a"); [ -n "$f" ] && { echo "$f" >>"$rt/elves"; break; }
    done
done
# the app binaries, staged with their final RUNPATH (the installer copies these, not the build tree's)
mkdir -p "$stage/appsbin"
for a in $app_names; do
    for d in $apps_builds; do
        f=$(find_exe "$d" "$a"); [ -n "$f" ] || continue
        cp "$f" "$stage/appsbin/$a"; break
    done
done
# libraries as the build trees resolve them (the build RUNPATH is still in the files at this point)
: >"$rt/libs"
while read -r f; do env -u LD_LIBRARY_PATH ldd "$f" 2>/dev/null | awk '/=>/ {print $3}' >>"$rt/libs"; done <"$rt/elves"
sort -u "$rt/libs" -o "$rt/libs"
qt_prefix=""
while read -r l; do
    case $(basename "$l") in libQt6Core.so.6) qt_prefix=$(dirname "$(dirname "$l")") ;; esac
done <"$rt/libs"
if [ -n "$qt_prefix" ]; then
    case $qt_prefix in
        /usr|/usr/*|/lib|/lib/*|/) die "the binaries link the system Qt ($qt_prefix): the runtime is copied from the Qt prefix they were built against (Qt 6.12), never from the distribution's" ;;
    esac
    ls_prefix=""
    while read -r l; do
        case $(basename "$l") in libLayerShellQtInterface.so.6) ls_prefix=$(dirname "$(dirname "$(dirname "$l")")") ;; esac
    done <"$rt/libs"
    # build-tree libraries are the ones that are not in the system: libtaosqt goes with the apps, the rest with Qt
    while read -r l; do
        case $(basename "$l") in
            libtaosqt.so*) cp -aL "$l" "$rt/apps-lib/" ;;
            libzim.so*|libxapian.so*) ;;
            *) case $l in
                   "$qt_prefix"/lib/*|"${ls_prefix:-/nonexistent}"/*) cp -aL "$l" "$rt/qt/lib/" ;;
                   /usr/*|/lib/*|/lib64/*) ;;
                   *) die "$l is a build-only library with no place in the installed runtime" ;;
               esac ;;
        esac
    done <"$rt/libs"
    # plugins and QML the shell and apps load (the greeter's set plus Controls, Shapes, Positioning, Test-free)
    for pd in "$qt_prefix" ${ls_prefix:+"$ls_prefix/lib/x86_64-linux-gnu"} ${ls_prefix:+"$ls_prefix"}; do
        for p in platforms/libqwayland.so platforms/libqoffscreen.so wayland-graphics-integration-client/*.so wayland-shell-integration/*.so \
                 wayland-decoration-client/*.so imageformats/libqjpeg.so imageformats/libqpng.so imageformats/libqsvg.so \
                 imageformats/libqgif.so platforminputcontexts/libcomposeplatforminputcontextplugin.so tls/*.so \
                 iconengines/*.so position/*.so; do
            for f in $(cd "$pd/plugins" 2>/dev/null && ls $p 2>/dev/null); do
                mkdir -p "$rt/qt/plugins/$(dirname "$f")"; cp -aL "$pd/plugins/$f" "$rt/qt/plugins/$f"
            done
        done
        for m in QtQml QtCore QtQuick QtPositioning; do
            [ -d "$pd/qml/$m" ] && { mkdir -p "$rt/qt/qml"; cp -a "$pd/qml/$m" "$rt/qt/qml/"; }
        done
    done
    rm -rf "$rt/qt/qml/QtQml/XmlListModel"
    for x in Pdf Scene2D Scene3D Designer tooling VirtualKeyboard; do rm -rf "$rt/qt/qml/QtQuick/$x"; done
    rm -rf "$rt"/qt/qml/QtQuick/Studio*
    # libraries the plugins and QML plug-ins need beyond the binaries' own
    for f in $(find "$rt/qt/plugins" "$rt/qt/qml" -name '*.so'); do
        env -u LD_LIBRARY_PATH LD_LIBRARY_PATH="$qt_prefix/lib${ls_prefix:+:$ls_prefix/lib/x86_64-linux-gnu}" ldd "$f" 2>/dev/null | awk '/=>/ {print $3}' | while read -r l; do
            case $l in "$qt_prefix"/lib/*|"${ls_prefix:-/nonexistent}"/*) cp -aLn "$l" "$rt/qt/lib/" ;; esac
        done
    done
    # a plugin whose own libraries are not part of this runtime is not part of it either (it could never load)
    for f in $(find "$rt/qt/plugins" "$rt/qt/qml" -name '*.so'); do
        if env -u LD_LIBRARY_PATH LD_LIBRARY_PATH="$rt/qt/lib" ldd "$f" 2>/dev/null | grep -q 'not found'; then
            rm -f "$f"; echo "note: left out $(basename "$f"): it needs a library that is not in the runtime"
        fi
    done
    # nothing under the runtime may point anywhere but at itself
    for f in $(find "$rt/qt" "$rt/apps-lib" -type f -name '*.so*'); do
        is_elf "$f" || continue
        case $f in "$rt"/apps-lib/*) setrp "$f" '$ORIGIN/../../qt/lib' require ;; "$rt"/qt/lib/*) setrp "$f" '$ORIGIN' require ;; *) setrp "$f" '$ORIGIN/../../lib' require ;; esac
    done
    # plugins sit two or three levels below qt/lib: use the path from their own directory
    for f in $(find "$rt/qt/plugins" "$rt/qt/qml" -type f -name '*.so'); do
        rel=$(dirname "${f#"$rt"/qt/}"); up=$(printf '%s' "$rel" | sed 's#[^/]*#..#g')
        setrp "$f" "\$ORIGIN/$up/lib" require
    done
    for f in "$stage"/bin/*; do setrp "$f" "$shell_runpath"; done
    for f in "$stage"/appsbin/*; do setrp "$f" "$apps_runpath"; done
    apps_libs="$apps_libs $rt/apps-lib"
    runtime_staged=1
else
    runtime_staged=0
    echo "note: the binaries do not link a Qt under a build prefix; no runtime is copied and no RUNPATH is rewritten"
fi

if [ "$runtime_staged" -eq 1 ]; then
    # --check-only proves all of this too. The final layout is built in the stage and loaded the way the desktop will load
    # it: with an EMPTY environment (RUNPATH is not transitive and LD_LIBRARY_PATH may not help), no file may resolve a
    # library outside the layout and the system, and none may be missing.
    # the layout is a second copy of everything staged: the stage must have room for it (it can be a RAM disk)
    used_kb=$(du -sk "$rt" "$stage/bin" "$stage/appsbin" | awk '{s += $1} END {print s}')
    free_kb=$(df -Pk "$stage" | awk 'NR==2 {print $4}')
    [ "${free_kb:-0}" -ge $((used_kb + 131072)) ] || die "the staging directory has $((free_kb / 1024)) MB free and the layout needs $((used_kb / 1024 + 128)) MB more; set TMPDIR to a disk"
    lay=$stage/layout/opt/taos
    mkdir -p "$lay/shell/bin" "$lay/apps/bin" "$lay/apps/lib" "$lay/qt"
    cp "$stage"/bin/* "$lay/shell/bin/"
    cp "$stage"/appsbin/* "$lay/apps/bin/"
    cp -a "$rt/apps-lib"/. "$lay/apps/lib/"
    for d in $apps_libs; do cp -a "$d"/lib*.so* "$lay/apps/lib/" 2>/dev/null || true; done
    cp -a "$rt/qt"/. "$lay/qt/"
    for need in qt/plugins/platforms/libqwayland.so qt/plugins/wayland-shell-integration/liblayer-shell.so \
                qt/lib/libLayerShellQtInterface.so.6 qt/qml/QtQml qt/qml/QtQuick/Controls qt/qml/QtQuick/Layouts \
                qt/qml/QtQuick/Window qt/qml/QtQuick/Shapes apps/lib/libtaosqt.so.0; do
        [ -e "$lay/$need" ] || die "the runtime lacks $need (the shell and the apps need it)"
    done
    gate_fail=""
    for f in "$lay"/shell/bin/* "$lay"/apps/bin/* "$lay"/apps/lib/libtaosqt* $(find "$lay/qt" -type f -name '*.so*'); do
        is_elf "$f" || continue
        rp=$(readelf -d "$f" 2>/dev/null | sed -n 's/.*\(RUNPATH\|RPATH\).*\[\(.*\)\].*/\2/p')
        case "$rp" in *"/home/"*|*"/tmp/"*|*"$stage"*) gate_fail="$gate_fail\n  $f: RUNPATH $rp" ;; esac
        out=$(env -i ldd "$f" 2>&1 || true)
        if printf '%s\n' "$out" | grep -q 'not found'; then gate_fail="$gate_fail\n  $f: $(printf '%s\n' "$out" | grep 'not found' | head -n 2 | tr -s ' \t' ' ' | tr '\n' ';')"; fi
        stray=$(printf '%s\n' "$out" | awk '/=>/ {print $3}' | grep -v -e "^$lay/" -e '^/lib' -e '^/usr/lib' | head -n 2 | tr '\n' ' ')
        [ -z "$stray" ] || gate_fail="$gate_fail\n  $f: resolves outside the layout: $stray"
    done
    [ -z "$gate_fail" ] || { printf 'install-desktop: the staged runtime does not load with an empty environment; nothing was installed:%b\n' "$gate_fail" >&2; exit 1; }
    echo "ok: every staged binary, library and plugin loads from the final layout with an empty environment"
    # and the greeter (it loads this runtime before anyone logs in) RUNS from it: --version exits before Qt starts, so
    # it proves nothing. The built-in demo is started offscreen for a few seconds: it must still be running at the end
    # and must have logged no QML or plugin error.
    gb=$(find_exe "$shell_build" taos-greeter)
    if [ -n "$gb" ]; then
        mkdir -p "$stage/greeter-check/bin" "$stage/gh" "$stage/gr"; chmod 700 "$stage/gr"
        cp "$gb" "$stage/greeter-check/bin/taos-greeter"
        ln -sfn "$lay/qt" "$stage/greeter-check/qt"
        setrp "$stage/greeter-check/bin/taos-greeter" '$ORIGIN/../qt/lib'
        greeter_smoke "$stage/greeter-check/bin/taos-greeter" "$lay/qt" "$stage/greeter-log" || { cat "$stage/greeter-log" >&2; die "the greeter does not run from the staged runtime"; }
        echo "ok: the greeter ran its demo from the staged runtime for 5 s with no QML or plugin error"
    else
        echo "note: no taos-greeter in the shell build: the greeter was not run from the staged runtime"
    fi
fi

# ---------------------------------------------------------------- stage: sway snippets
mkdir -p "$stage/sway.d"
snip() { # <source> <installed name>
    [ -r "$1" ] || die "missing snippet $1"
    # swayfx layer_effects: the dock snippet ships the line commented (plain sway rejects it); the installed
    # compositor is swayfx, so enable it. One line per namespace.
    sed -e 's/^#\(layer_effects "taos-dock" .*\)$/\1/' "$1" >"$stage/sway.d/$2"
}
snip "$here/shell/window/sway/05-session-env.conf" 05-session-env.conf
snip "$here/shell/overview/sway/40-overview.conf" 40-overview.conf
snip "$here/shell/sway/45-taos-display.conf" 45-taos-display.conf
snip "$here/shell/window/sway/46-taos-window.conf" 46-taos-window.conf
snip "$here/shell/sway/47-taos-dock.conf" 47-taos-dock.conf
snip "$here/shell/launcher/sway/48-taos-launcher.conf" 48-taos-launcher.conf
snip "$here/shell/frame/sway/49-taos-frame.conf" 49-taos-frame.conf
snip "$here/shell/sway/50-taos-audio-keys.conf" 50-taos-audio-keys.conf
for f in "$stage"/sway.d/*.conf; do
    if grep -E '^[[:space:]]*[^#[:space:]].*scratchpad_minimize|^[[:space:]]*scratchpad_minimize' "$f" >/dev/null; then
        die "$(basename "$f") sets scratchpad_minimize, which crashes the compositor on reload: refusing"
    fi
done
grep -q '^layer_effects "taos-dock" blur enable; blur_ignore_transparent enable; shadows enable; corner_radius 18$' \
    "$stage/sway.d/47-taos-dock.conf" || die "the dock snippet has no layer_effects line to enable"
# the same one-line-per-namespace form for the others
grep -q '^layer_effects "taos-launcher" ' "$stage/sway.d/48-taos-launcher.conf" || die "the launcher snippet lost its layer_effects line"

# ---------------------------------------------------------------- stage: the edited base config
[ -r "$sway_conf" ] || die "$sway_conf not found (is this taOS desktop installed?)"
# only the floating toggle binding moves; the launcher owns $mod+space
sed -E 's/^([[:space:]]*bindsym[[:space:]]+(--[A-Za-z-]+[[:space:]]+)*)(\$mod|Mod4|Super)\+space([[:space:]]+floating[[:space:]]+toggle[[:space:]]*)$/\1\3+Shift+space\4/' \
    "$sway_conf" >"$stage/sway-config"
n_changed=$(diff "$sway_conf" "$stage/sway-config" | grep -c '^>' || true)
[ "$n_changed" -le 1 ] || die "the base config edit would change $n_changed lines (expected at most 1)"

# ---------------------------------------------------------------- 1. validate the complete config
vroot=$stage/validate
mkdir -p "$vroot/sway.d" "$vroot/home/.config/taos/sway.d" "$vroot/run"
chmod 700 "$vroot/run"
# what /etc/taos/sway.d will hold: what is there now (minus files we replace) plus the new snippets
if [ -d "$sway_d" ]; then cp -a "$sway_d"/. "$vroot/sway.d/" 2>/dev/null || true; fi
cp "$stage"/sway.d/*.conf "$vroot/sway.d/"
# the config's absolute includes point into the temp copy; the person's own ~/.config is not read
sed -e "s|/etc/taos/sway.d|$vroot/sway.d|g" -e "s|~/.config/taos|$vroot/home/.config/taos|g" \
    -e "s|\$HOME/.config/taos|$vroot/home/.config/taos|g" "$stage/sway-config" >"$vroot/config"
# The GPU render node the headless validation start uses: TAOS_VALIDATE_RENDER_NODE, else the first one present.
vnode=${TAOS_VALIDATE_RENDER_NODE:-}
if [ -z "$vnode" ]; then
    for n in /dev/dri/renderD*; do [ -c "$n" ] && { vnode=$n; break; }; done
fi
if [ -z "$vnode" ] || [ ! -c "$vnode" ]; then
    echo "install-desktop: no GPU render node (/dev/dri/renderD*) found${TAOS_VALIDATE_RENDER_NODE:+, and TAOS_VALIDATE_RENDER_NODE=$TAOS_VALIDATE_RENDER_NODE is not a device}." >&2
    echo "  The compositor config is checked by starting the compositor headless, which needs a render node." >&2
    echo "  Set TAOS_VALIDATE_RENDER_NODE to one, or run on a machine with a GPU driver loaded." >&2
    exit 1
fi
validate_with() { # <sway binary>: sets vout, vrc, vread (1 when the compositor got as far as reading the config)
    vout=$(env -i PATH="$PATH" HOME="$vroot/home" XDG_RUNTIME_DIR="$vroot/run" WLR_BACKENDS=headless \
               WLR_RENDER_DRM_DEVICE=$vnode __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json WLR_LIBINPUT_NO_DEVICES=1 ${LD_LIBRARY_PATH:+LD_LIBRARY_PATH="$LD_LIBRARY_PATH"} \
               "$1" -C -d -c "$vroot/config" 2>&1) && vrc=0 || vrc=$?
    if printf '%s\n' "$vout" | grep -q -E 'Config command|Loading config|Read line'; then vread=1; else vread=0; fi
}
used=$sway
validate_with "$sway"
if [ "$vread" -eq 0 ] && [ -n "$sway_fallback" ]; then
    echo "note: $sway exited before reading the config (swayfx needs a GPU to start); validating with $sway_fallback"
    used=$sway_fallback
    validate_with "$sway_fallback"
fi
if [ "$vread" -eq 0 ]; then
    echo "install-desktop: $used exited (status $vrc) before it read the config, so nothing was validated; nothing was installed." >&2
    echo "  swayfx creates its GL renderer first and needs a GPU. Run this on the desktop itself, or pass --validate-with <plain sway>." >&2
    printf '%s\n' "$vout" | tail -n 3 >&2
    exit 1
fi
# plain sway does not know swayfx's commands: those are not defects of the snippets (the real swayfx knows them)
fx='layer_effects|blur|blur_|corner_radius|shadows|shadow_|default_dim_inactive|dim_inactive'
if "$used" --version 2>&1 | grep -qi swayfx; then fx='^$^'; fi
bad=$(printf '%s\n' "$vout" | grep -E 'Error on line|Overwriting binding|Duplicate' | grep -v -E "Unknown/invalid command '($fx)" || true)
if [ -n "$bad" ] || { [ "$vrc" -ne 0 ] && printf '%s\n' "$vout" | grep -E 'Error on line' | grep -q -v -E "Unknown/invalid command '($fx)"; }; then
    echo "install-desktop: the complete sway config does not validate (exit $vrc); nothing was installed:" >&2
    printf '%s\n' "${bad:-$vout}" | head -n 20 >&2
    exit 1
fi
echo "ok: the complete sway config validates with $used (no errors, no duplicate bindings)"
if [ "$check_only" -eq 1 ]; then echo "check only: nothing installed"; exit 0; fi

# ---------------------------------------------------------------- stage: shell.env (checked before anything changes)
: >"$stage/empty"
shell_env_src=$shell_env
[ -e "$shell_env" ] || shell_env_src=$stage/empty
if grep -Eq '^[[:space:]]*(export[[:space:]]+)?TAOS_SHELL_COMPONENTS=' "$shell_env_src"; then
    sed -E "s|^([[:space:]]*(export[[:space:]]+)?)TAOS_SHELL_COMPONENTS=.*\$|\\1TAOS_SHELL_COMPONENTS=\"$components\"|" "$shell_env_src" >"$stage/shell.env"
else
    { cat "$shell_env_src"; echo "TAOS_SHELL_COMPONENTS=\"$components\""; } >"$stage/shell.env"
fi
# A shell.env that sources an environment file under a home (the interim Qt of the build machine) must not survive: the
# runtime is in /opt/taos/qt now and every binary finds it through its own RUNPATH. native/shell-env-rewrite.sh parses the
# file with a small fixed grammar and REFUSES whatever it does not understand (quoted or $HOME sourcing, conditional or
# nested sourcing, several statements, unknown variables, any LD_LIBRARY_PATH): nothing is guessed, nothing is dropped.
if [ "${runtime_staged:-0}" -eq 1 ]; then
    sh "$here/shell-env-rewrite.sh" "$stage/shell.env" "$stage/shell.env.rw" || die "$shell_env cannot be carried over to the installed runtime safely (see above); fix it and run again. Nothing was installed."
    if ! cmp -s "$stage/shell.env" "$stage/shell.env.rw"; then
        echo "shell.env changes (- old / + new):"
        diff "$stage/shell.env" "$stage/shell.env.rw" | sed -n 's/^\([<>]\) /  \1 /p' || true
    fi
    mv "$stage/shell.env.rw" "$stage/shell.env"
fi
# LD_LIBRARY_PATH is searched BEFORE RUNPATH: no file the desktop reads at login may set it, in any form
ldp=""
for f in "$stage/shell.env" "$R"/etc/taos/session.env.d/*; do
    [ -r "$f" ] || continue
    if sed -e 's/#.*//' "$f" | grep -v -E '^[[:space:]]*unset[[:space:]]+LD_LIBRARY_PATH[[:space:]]*$' | grep -q 'LD_LIBRARY_PATH'; then ldp="$ldp $f"; fi
done
[ -z "$ldp" ] || die "these files still set LD_LIBRARY_PATH, which would override the RUNPATH of every installed binary:$ldp. Remove the setting and run again; nothing was installed."

# ---------------------------------------------------------------- 2. rollback script, then backups
# The rollback script is written FIRST, before anything on the system changes, from what exists now. It restores a
# saved path by copying the backup to a temporary name beside it and swapping that in (a directory is never moved
# away before its replacement is complete); a path that did not exist is moved aside.
themes_shipped=""
for t in "$here"/shell/common/resources/themes/*/ "$here"/shell/themes/*/; do [ -d "$t" ] && themes_shipped="$themes_shipped $(basename "$t")"; done
backup_paths="$shell_bin $apps_dir/bin $apps_dir/lib $R/opt/taos/qt $sway_d $sway_conf $shell_env $R/etc/fonts/conf.d/60-taos-theme-fonts.conf $R/etc/taos/owner-linux-user"
for n in taos-bar taos-overview taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-frame taos-notifyd taos-appgroups taos-shell-session taos-window-session-hook $app_names; do
    backup_paths="$backup_paths $local_bin/$n"
done
for d in "$R"/usr/local/share/applications/my.taos.*.desktop; do [ -e "$d" ] && backup_paths="$backup_paths $d"; done
for n in $themes_shipped; do backup_paths="$backup_paths $themes_dir/$n"; done
# icons the apps install are named in the rollback too
for ic in "$here"/apps/icons/hicolor/scalable/apps/*.svg; do [ -e "$ic" ] && backup_paths="$backup_paths $R/usr/local/share/icons/hicolor/scalable/apps/$(basename "$ic")"; done
for ic in "$here"/apps/icons/hicolor/*/apps/*.png; do
    [ -e "$ic" ] || continue
    backup_paths="$backup_paths $R/usr/local/share/icons/hicolor/$(basename "$(dirname "$(dirname "$ic")")")/apps/$(basename "$ic")"
done
# Every backup lives in ONE tree of its own (<root>/opt/taos/backups/<stamp>/<path>), never beside what it backs up: a
# backup next to a theme or a library directory would be scanned as if it were one, and a half-written copy must never
# look like a complete one. A backup is copied to <name>.part and renamed only when whole.
bk_root=$R/opt/taos/backups/$stamp
bk_of() { printf '%s' "$bk_root${1#"$R"}"; }
rb=$R/opt/taos/desktop-rollback-$stamp.sh
mkdir -p "$R/etc/taos" "$R/opt/taos" "$bk_root"
: >"$stage/backups"
for pth in $backup_paths; do
    if [ -e "$pth" ]; then echo "saved $pth" >>"$stage/backups"; else echo "absent $pth" >>"$stage/backups"; fi
done
{
    echo '#!/bin/sh'
    echo "# Undo install-desktop.sh ($stamp): put the backed-up directories and files back."
    echo "# Only COMPLETE backups are used (an interrupted one is left as <name>.part and ignored). Each is copied to a temporary"
    echo "# name beside its target and swapped in; what is replaced is kept as <name>.rolledback-<time>. Safe to run twice."
    echo "# Nothing is restarted."
    echo 'set -eu'
    echo 'rbs=$(date -u +%Y%m%d-%H%M%S)-$$'
    while read -r kind path; do
        bk=$(bk_of "$path")
        if [ "$kind" = saved ]; then
            echo "if [ -e '$bk' ]; then"
            echo "    rm -rf '$path.rb-'\"\$rbs\"; cp -a '$bk' '$path.rb-'\"\$rbs\""
            echo "    if [ -d '$path.rb-'\"\$rbs\" ]; then [ ! -e '$path' ] || mv '$path' '$path.rolledback-'\"\$rbs\"; mv '$path.rb-'\"\$rbs\" '$path'; else mv -f '$path.rb-'\"\$rbs\" '$path'; fi"
            echo "else echo 'no complete backup of $path (the install stopped before it): left as it is'; fi"
        else
            echo "[ ! -e '$path' ] || mv '$path' '$path.rolledback-'\"\$rbs\""
        fi
    done <"$stage/backups"
    echo "echo 'rolled back. Run restart-desktop-pieces.sh to start the old pieces.'"
} >"$rb"
chmod 0755 "$rb"
# room for the backups and the new files on the target (the stage was checked when it was made)
need_kb=262144
for pth in $backup_paths; do [ -e "$pth" ] && need_kb=$((need_kb + $(du -sk "$pth" | awk '{print $1}') * 2)); done
for tgt in "$R/opt/taos" "$R/usr/local" "$R/etc/taos"; do
    mkdir -p "$tgt"
    free_kb=$(df -Pk "$tgt" | awk 'NR==2 {print $4}')
    [ "${free_kb:-0}" -ge "$need_kb" ] || die "$tgt has $((free_kb / 1024)) MB free and the install needs about $((need_kb / 1024)) MB (backups included); nothing was changed"
done
while read -r kind path; do
    [ "$kind" = saved ] || continue
    bk=$(bk_of "$path")
    mkdir -p "$(dirname "$bk")"
    rm -rf "$bk.part" "$bk"
    cp -a "$path" "$bk.part"
    mv "$bk.part" "$bk"
done <"$stage/backups"
echo "backups made in $bk_root; rollback script: $rb"

# ---------------------------------------------------------------- 3. install
changes="$stage/changes"
: >"$changes"
put() { # <src> <dest> <mode>: copy beside, then rename, so a running copy keeps working
    mkdir -p "$(dirname "$2")"
    if [ ! -e "$2" ]; then echo "new $2" >>"$changes"; elif ! cmp -s "$1" "$2"; then echo "changed $2" >>"$changes"; fi
    cp --no-preserve=ownership "$1" "$2.new"
    chmod "$3" "$2.new"
    mv -f "$2.new" "$2"
}
mkdir -p "$shell_bin" "$local_bin"
for f in "$stage"/bin/*; do
    n=$(basename "$f")
    put "$f" "$shell_bin/$n" 0755
    # a wrapper: the Qt prefix and plugin paths come from shell.env, like the apps' wrappers
    sed -e "s|@NAME@|$n|g" -e "s|@APP_DIR@|/opt/taos/shell|g" "$here/apps/packaging/app-wrapper.in" >"$stage/wrapper"
    put "$stage/wrapper" "$local_bin/$n" 0755
done
echo "installed shell binaries to $shell_bin, wrappers to $local_bin"

( cd "$apps_dir/bin" 2>/dev/null && md5sum -- * 2>/dev/null ) >"$stage/apps-before" || true
args=""
if [ "$runtime_staged" -eq 1 ]; then
    # the Qt runtime, file by file (copy beside, rename over: a running process keeps the copy it has mapped)
    ( cd "$rt/qt" && find . \( -type f -o -type l \) ) >"$stage/rtlist"
    while IFS= read -r f; do
        mkdir -p "$R/opt/taos/qt/$(dirname "$f")"
        if [ ! -e "$R/opt/taos/qt/$f" ]; then echo "new $R/opt/taos/qt/$f" >>"$changes"
        elif ! cmp -s "$rt/qt/$f" "$R/opt/taos/qt/$f"; then echo "changed $R/opt/taos/qt/$f" >>"$changes"; fi
        cp -a --no-preserve=ownership "$rt/qt/$f" "$R/opt/taos/qt/$f.new"
        mv -f "$R/opt/taos/qt/$f.new" "$R/opt/taos/qt/$f"
    done <"$stage/rtlist"
    echo "installed the Qt runtime to $R/opt/taos/qt"
fi
if [ "$runtime_staged" -eq 1 ]; then args="$args --bin-dir '$stage/appsbin'"; else for d in $apps_builds; do args="$args --bin-dir '$d'"; done; fi
for d in $apps_libs; do args="$args --lib-dir '$d'"; done
eval "set -- $args"
sh "$here/apps/install-apps.sh" "$R/usr/local" --app-dir "$apps_dir" --runtime-app-dir /opt/taos/apps --no-icon-cache "$@"

( cd "$apps_dir/bin" 2>/dev/null && md5sum -- * 2>/dev/null ) >"$stage/apps-after" || true
mkdir -p "$themes_dir"
for t in "$here"/shell/common/resources/themes/*/; do
    n=$(basename "$t")
    mkdir -p "$themes_dir/$n"
    if [ ! -e "$themes_dir/$n/theme.json" ]; then echo "new $themes_dir/$n/theme.json" >>"$changes"
    elif ! cmp -s "$t"theme.json "$themes_dir/$n/theme.json"; then echo "changed $themes_dir/$n/theme.json" >>"$changes"; fi
    cp "$t"theme.json "$themes_dir/$n/theme.json.new"
    mv -f "$themes_dir/$n/theme.json.new" "$themes_dir/$n/theme.json"
done
# themes that ship as folders (Workbench, Parallax): the whole folder, wallpapers and fonts included, replaced file by file
for t in "$here"/shell/themes/*/; do
    [ -f "$t"theme.json ] || continue
    n=$(basename "$t")
    mkdir -p "$themes_dir/$n"
    (cd "$t" && find . -type f) | while IFS= read -r f; do
        mkdir -p "$themes_dir/$n/$(dirname "$f")"
        if [ ! -e "$themes_dir/$n/$f" ]; then echo "new $themes_dir/$n/$f" >>"$changes"
        elif ! cmp -s "$t$f" "$themes_dir/$n/$f"; then echo "changed $themes_dir/$n/$f" >>"$changes"; fi
        cp "$t$f" "$themes_dir/$n/$f.new"
        mv -f "$themes_dir/$n/$f.new" "$themes_dir/$n/$f"
    done
done
echo "installed themes to $themes_dir"
# Fonts a theme bundles (themes/<id>/fonts/*.ttf): fontconfig must know them so the compositor's title bars (pango) can use
# them too. One drop-in names the theme folder; no font is copied anywhere else.
fc_dir=$R/etc/fonts/conf.d
mkdir -p "$fc_dir"
cat >"$stage/fc.conf" <<'FC'
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<!-- Installed by native/install-desktop.sh: the fonts the taOS themes bundle (usr/share/taos/themes/<id>/fonts). -->
<fontconfig>
  <dir>/usr/share/taos/themes</dir>
</fontconfig>
FC
put "$stage/fc.conf" "$fc_dir/60-taos-theme-fonts.conf" 0644
if [ -z "$root" ] && command -v fc-cache >/dev/null 2>&1; then
    fc-cache -s "$themes_dir" 2>/dev/null && echo "fontconfig cache refreshed for $themes_dir"
fi

mkdir -p "$sway_d"
for f in "$stage"/sway.d/*.conf; do put "$f" "$sway_d/$(basename "$f")" 0644; done
echo "installed sway snippets to $sway_d"
if [ "$n_changed" -eq 1 ]; then
    put "$stage/sway-config" "$sway_conf" 0644
    echo "moved \$mod+space floating toggle to \$mod+Shift+space in $sway_conf"
else
    echo "$sway_conf: no \$mod+space floating toggle line to move (already moved, or bound otherwise)"
fi

mkdir -p "$(dirname "$shell_env")"
put "$stage/shell.env" "$shell_env" 0644
# The interim sign-in of 2026-12-03 (a copy of libtaosqt in apps/lib/sso-20261203 and a transient user unit) is NOT removed
# here: it is retired by native/retire-interim-signin.sh, a separate step that runs only after the installed taos-session
# has been seen to acquire and report a session.

# The install owner's Linux account is linked to their taOS person automatically (the controller reads this
# root-owned file; see the desktop sign-in socket). Written once, never overwritten, so an update on an
# existing install links the owner without anyone running a command and never undoes a later change.
owner_file=$R/etc/taos/owner-linux-user
if [ ! -e "$owner_file" ]; then
    owner=${TAOS_OWNER_USER:-${SUDO_USER:-}}
    if [ -n "$owner" ] && [ "$owner" != root ] && id "$owner" >/dev/null 2>&1; then
        printf '%s\n' "$owner" >"$stage/owner-linux-user"
        put "$stage/owner-linux-user" "$owner_file" 0644
        echo "linked the Linux account '$owner' to this install's owner ($owner_file)"
    else
        echo "note: the install owner's Linux account is not known (set TAOS_OWNER_USER); the desktop will ask for a taOS sign-in until it is linked"
    fi
fi
echo "TAOS_SHELL_COMPONENTS=\"$components\" in $shell_env"


# modes and owners: what the pre-login greeter and every other user read must be readable by them, owned by root
for d in "$R/opt/taos/qt" "$apps_dir" "$shell_bin" "$themes_dir" "$sway_d"; do
    [ -e "$d" ] && [ ! -L "$d" ] || continue   # never chmod through a symlink
    chmod -R u=rwX,go=rX "$d"
    if [ "$(id -u)" -eq 0 ]; then chown -R root:root "$d"; fi
done

# ---------------------------------------------------------------- 3a. nothing installed may point at a build tree or a home
bad_rp=""
for f in "$shell_bin"/* "$apps_dir"/bin/* "$apps_dir"/lib/* ; do
    [ -f "$f" ] && is_elf "$f" || continue
    case $f in *.prev*|*.bak*|*.rolledback*) continue ;; esac   # old copies kept beside, never run by name
    rp=$(readelf -d "$f" 2>/dev/null | sed -n 's/.*\(RUNPATH\|RPATH\).*\[\(.*\)\].*/\2/p')
    case "$rp" in *"/home/"*|*"/tmp/"*) bad_rp="$bad_rp\n  $f: $rp" ;; esac
done
if [ "$runtime_staged" -eq 1 ]; then
    for f in $(find "$R/opt/taos/qt" -type f -name '*.so*'); do
        rp=$(readelf -d "$f" 2>/dev/null | sed -n 's/.*\(RUNPATH\|RPATH\).*\[\(.*\)\].*/\2/p')
        case "$rp" in *"/home/"*|*"/tmp/"*) bad_rp="$bad_rp\n  $f: $rp" ;; esac
    done
fi
[ -z "$bad_rp" ] || { printf 'install-desktop: installed files whose RUNPATH points into a build directory or a home:%b\n' "$bad_rp" >&2; exit 1; }

# ---------------------------------------------------------------- 3b. what applies how
apps_changed=$(diff "$stage/apps-before" "$stage/apps-after" 2>/dev/null | sed -n 's/^> [0-9a-f]*  *//p' | tr '\n' ' ')
bins_changed=$(sed -n "s#^\(changed\|new\) $shell_bin/##p" "$changes" | grep -v '\.new$' | tr '\n' ' ')
snips_changed=$(sed -n "s#^\(changed\|new\) $sway_d/##p" "$changes" | tr '\n' ' ')
data_changed=$(grep -c " $themes_dir/\| $fc_dir/" "$changes" || true)
echo
echo "=== what this changed, and what it needs ==="
echo "Running processes keep what they started with. Nothing was restarted or reloaded."
if [ -n "$snips_changed" ]; then
    echo "COMPOSITOR CONFIG RELOAD needed (swaymsg reload, as the logged-in user, or restart-desktop-pieces.sh --reload):"
    echo "  sway snippets changed: $snips_changed"
    echo "  new for_window rules apply to windows opened after the reload; 'exec' lines (not exec_always) do not run again."
else
    echo "compositor config reload: not needed (no sway snippet changed)"
fi
pieces_restart=""
for c in $components; do case " $bins_changed " in *" $c "*) pieces_restart="$pieces_restart $c";; esac; done
if [ -n "$pieces_restart" ]; then
    echo "SHELL PIECES RESTART needed (restart-desktop-pieces.sh, as the logged-in user; no window is closed):"
    echo "  changed:$pieces_restart"
else
    echo "shell pieces restart: not needed (no bar, overview, dock, launcher or frame binary changed)"
fi
case " $bins_changed " in *" taos-window "*) echo "taos-window changed: the running mode daemon keeps the old binary until the session is restarted (restart-desktop-pieces.sh never restarts it).";; esac
case " $bins_changed " in *" taos-window-session-hook "*) echo "taos-window-session-hook changed: the running watcher keeps the old copy; stop it by its pid (it is a sh script named taos-window-session-hook) and start the new one, or log out and in. The new copy is single-instance and exits when its compositor socket is gone.";; esac
case " $bins_changed " in *" taos-theme "*|*" taos-appgroups "*|*" taos-display "*|*" taos-search "*) echo "command line tools changed (${bins_changed}): used by the next command, nothing to restart.";; esac
if [ -n "$apps_changed" ]; then
    echo "APPS changed: $apps_changed"
    echo "  open copies keep running the old binary. Close them and open them again."
    echo "  The new apps keep their single-instance socket in \$XDG_RUNTIME_DIR/taos (the old ones used /tmp): while an OLD copy is"
    echo "  still open, starting the app again opens a SECOND copy instead of raising the first. Close old windows first."
fi
if [ "$data_changed" -gt 0 ]; then
    echo "themes, wallpapers and fonts: $data_changed file(s) changed. No restart: the theme list is read when a theme is chosen."
    echo "  Bundled fonts reach the compositor's title bars through fontconfig; sway reads fonts when its config loads, so they show after the reload above."
fi
echo "============================================="

# ---------------------------------------------------------------- 4. done
echo
echo "Nothing was restarted or reloaded. To use the new pieces, as the logged-in user:"
echo "  sh $here/restart-desktop-pieces.sh [--reload]"
echo "Rollback:"
echo "  sh $rb"
