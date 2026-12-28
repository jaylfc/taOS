#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Build and install the org.taos.kwin.glassregion QML plugin into /opt/taos/kwin/lib/qml.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=/opt/taos/kwin
jobs=2
while [ $# -gt 0 ]; do
    case "$1" in
        --out) out=${2:?--out needs a directory}; shift 2 ;;
        --jobs) jobs=${2:?--jobs needs a number}; shift 2 ;;
        *) echo "usage: build.sh [--out DIR] [--jobs N]" >&2; exit 2 ;;
    esac
done
work=$(mktemp -d "${TMPDIR:-/tmp}/taos-glassregion.XXXXXX")
trap 'rm -rf "$work"' EXIT
cmake -S "$here" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$out"
cmake --build "$work/build" -j"$jobs"
cmake --install "$work/build"
