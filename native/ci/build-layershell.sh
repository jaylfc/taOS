#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Build LayerShellQt (and the extra-cmake-modules it needs) from pinned source
# against the given Qt, into a private prefix. Hosted Ubuntu ships neither a
# LayerShellQt nor an ECM that is new enough for a Qt 6.12 build.
#   native/ci/build-layershell.sh <qt prefix> <install prefix>
set -euo pipefail
QT=${1:?usage: build-layershell.sh <qt prefix> <install prefix>}
PREFIX=${2:?usage: build-layershell.sh <qt prefix> <install prefix>}
# Tag and commit: whichever server answers, only exactly this commit is built.
ECM_TAG=v6.26.0
ECM_COMMIT=a1dac86d6c848473d840b748b82694ef6916a3ca
LSQT_TAG=v6.6.0
LSQT_COMMIT=0665a494323c828b69c9e6125135287c0e2559d4
if [ -f "$PREFIX/lib/cmake/LayerShellQt/LayerShellQtConfig.cmake" ] || ls "$PREFIX"/lib/*/cmake/LayerShellQt/LayerShellQtConfig.cmake >/dev/null 2>&1; then
  echo "LayerShellQt already present in $PREFIX"
  exit 0
fi
W=$(mktemp -d)
# fetch <dir> <tag> <commit> <url>...: the first server that has the commit wins. KDE's own server refuses
# GitHub's runners at times (403), so KDE's mirror on GitHub is asked first.
fetch() {
  local dir=$1 tag=$2 commit=$3 url got
  shift 3
  for url in "$@"; do
    rm -rf "$dir"
    if git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$tag" "$url" "$dir"; then
      got=$(git -C "$dir" rev-parse HEAD)
      [ "$got" = "$commit" ] && return 0
      echo "build-layershell: $url has $got for $tag, expected $commit" >&2
    fi
  done
  echo "build-layershell: no server gave $tag at $commit" >&2
  return 1
}
# Qt 6.12's private Wayland headers name struct wl_fixes (libwayland 1.24); Ubuntu has 1.22.
echo 'struct wl_fixes;' > "$W/shim.h"
fetch "$W/ecm" "$ECM_TAG" "$ECM_COMMIT" \
  https://github.com/KDE/extra-cmake-modules.git https://invent.kde.org/frameworks/extra-cmake-modules.git
cmake -S "$W/ecm" -B "$W/ecm-b" -G Ninja -DCMAKE_INSTALL_PREFIX="$PREFIX" -DBUILD_TESTING=OFF -DBUILD_HTML_DOCS=OFF -DBUILD_MAN_DOCS=OFF -DBUILD_QTHELP_DOCS=OFF
cmake --install "$W/ecm-b"
fetch "$W/lsqt" "$LSQT_TAG" "$LSQT_COMMIT" \
  https://github.com/KDE/layer-shell-qt.git https://invent.kde.org/plasma/layer-shell-qt.git
cmake -S "$W/lsqt" -B "$W/lsqt-b" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="$QT;$PREFIX" -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DCMAKE_CXX_FLAGS="-include $W/shim.h" -DBUILD_TESTING=OFF -DBUILD_WITH_QT6=ON
cmake --build "$W/lsqt-b" --parallel
cmake --install "$W/lsqt-b"
rm -rf "$W"
