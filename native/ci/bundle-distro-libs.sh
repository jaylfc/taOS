#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# bundle-distro-libs.sh: collect the build machine's libraries the bundle has to carry because Debian 13 has
# no package with that soname (libzim.so.8 and the ICU it uses, on an Ubuntu 24.04 runner), with their
# licence texts.
#
#   bundle-distro-libs.sh --libs DIR --licences DIR --sources DIR <library>...
#
#   --libs DIR       gets each named library and whatever it needs that runtime-libs.list does not list, under
#                    its soname, with RUNPATH $ORIGIN (install-desktop.sh takes DIR as --apps-lib)
#   --licences DIR   gets the copyright file of each package those came from, the GPL texts they refer to, and
#                    SOURCES.txt naming the exact source package versions
#   --sources DIR    gets the source archives of the GPL code among them (fetch-source.sh, exactly the installed
#                    version) and our build scripts; SOURCES.txt names each with its SHA-256, and
#                    publish-native-bundle.sh refuses to publish the bundle without them
#   <library>        a library file, for example /usr/lib/x86_64-linux-gnu/libzim.so.8
set -eu
here=$(cd "$(dirname "$0")" && pwd)
die() { echo "bundle-distro-libs: $*" >&2; exit 1; }
libs=""
licences=""
sourcedir=""
while [ $# -gt 0 ]; do
    case $1 in
        --libs) libs=${2:?}; shift 2 ;;
        --licences) licences=${2:?}; shift 2 ;;
        --sources) sourcedir=${2:?}; shift 2 ;;
        -*) die "unknown option $1" ;;
        *) break ;;
    esac
done
[ -n "$libs" ] && [ -n "$licences" ] && [ -n "$sourcedir" ] && [ $# -gt 0 ] ||
    die "usage: --libs DIR --licences DIR --sources DIR <library>..."
command -v patchelf >/dev/null || die "patchelf is required"
mkdir -p "$libs" "$licences" "$sourcedir"

# "<soname> <path>" of every named library and of everything each one loads
found=""
for lib in "$@"; do
    [ -e "$lib" ] || die "$lib does not exist"
    out=$(ldd "$lib") || die "ldd failed on $lib"
    case $out in *"not found"*) die "$lib has unresolved libraries on this machine" ;; esac
    found="$found
$(basename "$lib") $lib
$(printf '%s\n' "$out" | awk '/=>/ {print $1, $3}')"
done

sources=""
wanted=""
while read -r soname path; do
    [ -n "$soname" ] || continue
    # listed: the installer requires the Debian package, so no copy travels in the bundle
    if awk -v s="$soname" '$1 == s {found=1} END {exit !found}' "$here/runtime-libs.list"; then continue; fi
    cp -L "$path" "$libs/$soname"
    chmod 0644 "$libs/$soname"
    patchelf --set-rpath '$ORIGIN' "$libs/$soname"
    real=$(readlink -f "$path")
    pkg=$(dpkg -S "$real" 2>/dev/null | head -n 1 | cut -d: -f1)
    [ -n "$pkg" ] || die "no package owns $real: its licence cannot be shipped"
    [ -r "/usr/share/doc/$pkg/copyright" ] || die "$pkg has no copyright file"
    cp -L "/usr/share/doc/$pkg/copyright" "$licences/$pkg.copyright"
    info=$(dpkg-query -W -f '${source:Package} ${source:Version}' "$pkg")
    # code of another package linked in statically would have its own licence and source: nothing here covers that
    static=$(dpkg-query -W -f '${Built-Using}${Static-Built-Using}' "$pkg")
    [ -z "$static" ] || die "$pkg is built with code of other packages ($static): decide their licences and sources first"
    # every carried source package is decided here; an unknown one stops the build
    case ${info%% *} in
        libzim) wanted="$wanted
$info" ;;   # GPL: its source ships beside the bundle
        icu) ;;           # Unicode licence: the licence text is enough
        libyaml) ;;       # MIT: the licence text is enough
        *) die "no source decision for ${info%% *} (from $pkg): check its licence and add it here" ;;
    esac
    sources="$sources
$soname: binary package $pkg, source package $info, unmodified apart from the RUNPATH"
done <<EOF
$(printf '%s\n' "$found" | sort -u)
EOF
[ -n "$sources" ] || die "nothing to bundle: every library is listed in runtime-libs.list"
offer=""
while read -r name version; do
    [ -n "$name" ] || continue
    got=$(sh "$here/fetch-source.sh" "$name" "$version" "$sourcedir") || die "no source for $name $version"
    offer="$offer
$got"
done <<EOF
$(printf '%s\n' "$wanted" | sort -u)
EOF
if [ -n "$offer" ]; then
    tar -czf "$sourcedir/taos-bundled-libs-build.tar.gz" -C "$here" bundle-distro-libs.sh fetch-source.sh runtime-libs.list
    offer="$offer
$(sha256sum "$sourcedir/taos-bundled-libs-build.tar.gz" | awk '{print $1}') taos-bundled-libs-build.tar.gz"
fi
{
    echo "Libraries in /opt/taos/apps/lib taken from $(. /etc/os-release && echo "$PRETTY_NAME")."
    echo "Their source packages are in that distribution's archive (Ubuntu: https://launchpad.net/ubuntu/+source/<package>/<version>)."
    printf '%s\n' "$sources"
    if [ -n "$offer" ]; then
        echo
        echo "libzim is GPL-2.0-or-later with some files GPL-3.0-or-later, so as a whole GPL-3.0-or-later. It loads libxapian"
        echo "(GPL-2.0-or-later), libzstd (BSD-3-Clause or GPL-2.0) and liblzma (public domain) from the distribution's own"
        echo "packages: those are not carried here, and none of them is linked into it statically."
        echo
        echo "Source archives (sha256, file name) of the GPL code carried here, attached to the release this bundle came from,"
        echo "with the scripts that took the libraries into the bundle. No patches beyond the ones in the .debian archive:"
        printf '%s\n' "$offer" | awk 'NF == 2 {print "source", $1, $2}'
    fi
} >"$licences/SOURCES.txt"
# the copyright files point at these instead of carrying the text
for t in GPL-2 GPL-3; do
    [ -r "/usr/share/common-licenses/$t" ] || die "/usr/share/common-licenses/$t is missing"
    cp -L "/usr/share/common-licenses/$t" "$licences/$t"
done
echo "bundle-distro-libs: collected $(ls "$libs" | tr '\n' ' ')"
