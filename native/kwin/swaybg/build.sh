#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# build.sh [--out DIR]: build taos-kwin-swaybg, the wallpaper layer of the KWin session, from the
# pinned upstream swaybg release plus taos-swaybg-namespace.patch. The binary is never committed.
# DIR/bin/taos-kwin-swaybg is the result (default: ./out). Needs meson, ninja, a C compiler and the
# development packages of wayland, wayland-protocols, cairo and gdk-pixbuf (Debian: build-dep swaybg).
#
# swaybg is MIT licensed (see LICENSE). The one change lets the layer-shell namespace come from
# SWAYBG_NAMESPACE, so KWin treats the layer as the desktop (drawn behind the Overview and the desktop
# grid). It owes an upstream request for a namespace option; the own wallpaper client of the plan
# (spec section 3.4) replaces this build.
set -eu
version=1.2.1
sha256=45c4a1a3b83c86ddc321a6136402b708f195a022d0ccee4641b23d14c3a3c25e
url="https://github.com/swaywm/swaybg/archive/refs/tags/v$version.tar.gz"
here=$(cd "$(dirname "$0")" && pwd)
out=$PWD/out
while [ $# -gt 0 ]; do
    case $1 in
        --out) out=${2:?--out needs a directory}; shift 2 ;;
        *) echo "usage: build.sh [--out DIR]" >&2; exit 2 ;;
    esac
done
work=$(mktemp -d "${TMPDIR:-/tmp}/taos-swaybg.XXXXXX")
trap 'rm -rf "$work"' EXIT
curl -fsSL -o "$work/swaybg.tar.gz" "$url"
echo "$sha256  $work/swaybg.tar.gz" | sha256sum -c - >/dev/null || { echo "build.sh: tarball checksum mismatch" >&2; exit 1; }
tar -xzf "$work/swaybg.tar.gz" -C "$work"
(cd "$work" && patch -p0 <"$here/taos-swaybg-namespace.patch")
meson setup "$work/build" "$work/swaybg-$version" -Dman-pages=disabled -Dgdk-pixbuf=enabled --buildtype=release >/dev/null
ninja -C "$work/build" >/dev/null
mkdir -p "$out/bin"
install -m 755 "$work/build/swaybg" "$out/bin/taos-kwin-swaybg"
echo "build.sh: built $out/bin/taos-kwin-swaybg"
