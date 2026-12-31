#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Install the native taOS apps (Dashboard, Notifications, Decisions, Settings, Agents, Messages, Store) so they launch from the dock.
#
#   install-apps.sh <prefix> [--app-dir DIR] [--runtime-app-dir DIR] [--bin-dir DIR]... [--no-icon-cache]
#
#   <prefix>      where the wrappers, .desktop files and icons go (for example /usr/local)
#   --app-dir     where the real binaries go (default /opt/taos/apps, giving DIR/bin/<name>)
#   --runtime-app-dir  the app directory as the running system sees it, written into the wrappers
#                 (default: --app-dir; differs only when installing into a staging root)
#   --bin-dir     a build directory to search for the binaries (repeatable; searched recursively)
#   --runpath R   rewrite the RUNPATH of each installed binary to R (native/set-runpath.cmake) before it is put in place,
#                 so no installed binary points into a build directory
#   --lib-dir     a directory whose lib*.so* files are copied to <app-dir>/lib (repeatable): the private copy of
#                 libzim and libxapian that Survival Studio loads through its RPATH ($ORIGIN/../lib)
#
# Installs, for each of taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-projects taos-store:
#   <app-dir>/bin/<name>                         the real binary
#   <prefix>/bin/<name>                          a wrapper that sources /etc/taos/shell.env, then execs the binary
#   <prefix>/share/applications/my.taos.<x>.desktop
#   <prefix>/share/icons/hicolor/scalable/apps/my.taos.<x>.svg (and the fallback icon)
# Missing binaries are skipped with a warning (the exit status is 1 if none was found).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
prefix=${1:-}
[ -n "$prefix" ] || { echo "usage: $0 <prefix> [--app-dir DIR] [--bin-dir DIR]..." >&2; exit 2; }
shift
app_dir=/opt/taos/apps
runtime_dir=""
bin_dirs=""
lib_dirs=""
icon_cache=1
runpath=""
while [ $# -gt 0 ]; do
    case $1 in
        --app-dir) app_dir=${2:?}; shift 2 ;;
        --runtime-app-dir) runtime_dir=${2:?}; shift 2 ;;
        --bin-dir) bin_dirs="$bin_dirs
${2:?}"; shift 2 ;;
        --runpath) runpath=${2:?}; shift 2 ;;
        --lib-dir) lib_dirs="$lib_dirs
${2:?}"; shift 2 ;;
        --no-icon-cache) icon_cache=0; shift ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done
[ -n "$bin_dirs" ] || bin_dirs=$here
[ -n "$runtime_dir" ] || runtime_dir=$app_dir
# bin_dirs and lib_dirs hold one directory per line, so a directory name with a space in it stays whole.
first_exe() { # <name>: the first executable file of that name under any --bin-dir (prints nothing when there is none)
    printf '%s\n' "$bin_dirs" | {
        while IFS= read -r d; do
            [ -n "$d" ] || continue
            s=$(find "$d" -type f -name "$1" -perm -u+x 2>/dev/null | head -n 1)
            if [ -n "$s" ]; then printf '%s\n' "$s"; break; fi
        done
        true
    }
}

fix_runpath() { # <file>: only when --runpath was given
    [ -z "$runpath" ] || cmake "-DFILE=$1" "-DRPATH=$runpath" -P "$here/../set-runpath.cmake" >/dev/null || { echo "install-apps: could not set the runpath of $1" >&2; exit 1; }
}
found=0
mkdir -p "$app_dir/bin" "$prefix/bin" "$prefix/share/applications" "$prefix/share/icons/hicolor/scalable/apps"
for desktop in "$here"/desktop/my.taos.*.desktop; do
    [ -e "$desktop" ] || continue
    id=$(basename "$desktop" .desktop)
    name=$(sed -n 's/^Exec=//p' "$desktop" | head -n 1 | awk '{print $1}')
    [ -n "$name" ] || { echo "install-apps: no Exec in $desktop (skipped)" >&2; continue; }
    src=$(first_exe "$name")
    if [ -z "$src" ]; then
        echo "install-apps: $name not found under: $(printf %s "$bin_dirs" | tr "\n" " ") (skipped)" >&2
        continue
    fi
    found=$((found + 1))
    # copy beside, then rename: a running copy of the app keeps working (no "text file busy")
    install -m 0755 "$src" "$app_dir/bin/$name.new"
    fix_runpath "$app_dir/bin/$name.new"
    mv -f "$app_dir/bin/$name.new" "$app_dir/bin/$name"
    sed -e "s|@NAME@|$name|g" -e "s|@APP_DIR@|$runtime_dir|g" "$here/packaging/app-wrapper.in" >"$prefix/bin/$name.tmp"
    chmod 0755 "$prefix/bin/$name.tmp"
    mv -f "$prefix/bin/$name.tmp" "$prefix/bin/$name"
    install -m 0644 "$desktop" "$prefix/share/applications/$id.desktop"
    echo "installed $name -> $app_dir/bin/$name, wrapper $prefix/bin/$name"
done
# Compatibility shim: `taos-providers` opens Models on the Cloud services page.
if [ -x "$prefix/bin/taos-models" ]; then
    printf '#!/bin/sh\nexec "%s/bin/taos-models" --page cloud "$@"\n' "$prefix" >"$prefix/bin/taos-providers.tmp"
    chmod 0755 "$prefix/bin/taos-providers.tmp"
    mv -f "$prefix/bin/taos-providers.tmp" "$prefix/bin/taos-providers"
    rm -f "$app_dir/bin/taos-providers" # the separate Providers program of an earlier install: nothing runs it now
fi
# Command line tools of the apps: the binary and the same wrapper (so the Qt environment is set), no launcher entry.
#   taos-webapp   the web apps engine: web app instances launch as `taos-webapp launch <id>` from their .desktop files
#   taos-session  the desktop's shared taOS sign-in: status, login (password on stdin), logout
#   taos-store-index  builds the Store's search index; the Store starts it from its own directory
for name in taos-webapp taos-survival-cli taos-session taos-store-index; do
    src=$(first_exe "$name")
    if [ -z "$src" ]; then
        echo "install-apps: $name not found under: $(printf %s "$bin_dirs" | tr "\n" " ") (skipped)" >&2
        continue
    fi
    install -m 0755 "$src" "$app_dir/bin/$name.new"
    fix_runpath "$app_dir/bin/$name.new"
    mv -f "$app_dir/bin/$name.new" "$app_dir/bin/$name"
    sed -e "s|@NAME@|$name|g" -e "s|@APP_DIR@|$runtime_dir|g" "$here/packaging/app-wrapper.in" >"$prefix/bin/$name.tmp"
    chmod 0755 "$prefix/bin/$name.tmp"
    mv -f "$prefix/bin/$name.tmp" "$prefix/bin/$name"
    echo "installed $name -> $app_dir/bin/$name, wrapper $prefix/bin/$name"
done
# private shared libraries of an app (libzim, libxapian): copied beside the binaries, replaced by rename so a running
# app keeps the copy it has mapped
while IFS= read -r d; do
    [ -n "$d" ] || continue
    mkdir -p "$app_dir/lib"
    for so in "$d"/lib*.so*; do
        [ -e "$so" ] || { echo "install-apps: --lib-dir '$d' holds no lib*.so* file" >&2; exit 1; }
        cp -a --no-preserve=ownership "$so" "$app_dir/lib/$(basename "$so").new"
        mv -f "$app_dir/lib/$(basename "$so").new" "$app_dir/lib/$(basename "$so")"
        echo "installed library $(basename "$so") -> $app_dir/lib"
    done
done <<EOF
$lib_dirs
EOF
for svg in "$here"/icons/hicolor/scalable/apps/*.svg; do
    install -m 0644 "$svg" "$prefix/share/icons/hicolor/scalable/apps/$(basename "$svg")"
done
# All three icon sets (Waves, Glass, Contrast; dark and light) for Settings selection and tile lookup.
if [ -d "$here/icons/taos-sets" ]; then
    for setdir in "$here"/icons/taos-sets/*/*; do
        [ -d "$setdir" ] || continue
        rel=${setdir#"$here/icons/"}
        mkdir -p "$prefix/share/icons/$rel"
        for svg in "$setdir"/*.svg; do
            [ -e "$svg" ] || continue
            install -m 0644 "$svg" "$prefix/share/icons/$rel/$(basename "$svg")"
        done
    done
fi
# bitmap sizes of icons that have them (Survival Studio): <prefix>/share/icons/hicolor/<N>x<N>/apps/
for png in "$here"/icons/hicolor/*/apps/*.png; do
    [ -e "$png" ] || continue
    sz=$(basename "$(dirname "$(dirname "$png")")")
    mkdir -p "$prefix/share/icons/hicolor/$sz/apps"
    install -m 0644 "$png" "$prefix/share/icons/hicolor/$sz/apps/$(basename "$png")"
done
if [ "$icon_cache" -eq 1 ] && command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$prefix/share/icons/hicolor" 2>/dev/null || true
fi
[ "$found" -gt 0 ]
