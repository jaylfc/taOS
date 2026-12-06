#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# install.sh [--destdir DIR] [--prefix /opt/taos/kwin]
#
# Installs the taOS KWin session component from this directory, as laid out by layout.tsv, into
# DIR/PREFIX. The session package and the desktop installer call this; the tests call it with an empty
# DIR. Each file is written next to its place and renamed into it, so a running session never sees a
# half-written file. Nothing outside DIR/PREFIX is touched. The compiled wallpaper layer
# (bin/taos-kwin-swaybg) is not installed here: build it with swaybg/build.sh.
set -eu
here=$(dirname "$0")
destdir=
prefix=/opt/taos/kwin
while [ $# -gt 0 ]; do
    case $1 in
        --destdir) destdir=${2:?--destdir needs a directory}; shift 2 ;;
        --prefix) prefix=${2:?--prefix needs a path}; shift 2 ;;
        *) echo "usage: install.sh [--destdir DIR] [--prefix PATH]" >&2; exit 2 ;;
    esac
done
root=$destdir$prefix
tab=$(printf '\t')
mkdir -p "$root"
while IFS="$tab" read -r kind mode src dst; do
    case $kind in ''|'#'*) continue ;; esac
    case $kind in
        f)
            [ -f "$here/$src" ] || { echo "install.sh: $src is missing from the tree" >&2; exit 1; }
            mkdir -p "$root/$(dirname "$dst")"
            cp "$here/$src" "$root/$dst.taos-new"
            chmod "$mode" "$root/$dst.taos-new"
            mv -f "$root/$dst.taos-new" "$root/$dst" ;;
        l)
            # src is the link path, dst its target
            mkdir -p "$root/$(dirname "$src")"
            ln -sfn "$dst" "$root/$src.taos-new"
            mv -fT "$root/$src.taos-new" "$root/$src" ;;
        *) echo "install.sh: bad layout line: $kind" >&2; exit 1 ;;
    esac
done <"$here/layout.tsv"
echo "install.sh: installed into $root"
