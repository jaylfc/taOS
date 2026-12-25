#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Install Qt (base: Core Gui Qml Quick QuickControls2 QuickShapes Test Network DBus,
# qmllint, the private Wayland client headers LayerShellQt needs, and Qt Shader
# Tools so the build can compile shaders with qsb) with aqtinstall.
#   native/ci/install-qt.sh <qt root dir>
# The result is <qt root>/<version>/gcc_64, the CMAKE_PREFIX_PATH the builds use.
# qsb stays on the build machine. The bundle ships compiled .qsb files, not the compiler.
set -euo pipefail
ROOT=${1:?usage: install-qt.sh <qt root dir>}
QT_VERSION=${QT_VERSION:-6.12.1}
AQT_VERSION=${AQT_VERSION:-3.3.0}
PREFIX="$ROOT/$QT_VERSION/gcc_64"
need_base=0
need_qsb=0
if [ ! -x "$PREFIX/bin/qmllint" ]; then
  need_base=1
fi
if [ ! -x "$PREFIX/bin/qsb" ]; then
  need_qsb=1
fi
if [ "$need_base" = 0 ] && [ "$need_qsb" = 0 ]; then
  echo "Qt $QT_VERSION already present in $ROOT"
  exit 0
fi
V=$(mktemp -d)
python3 -m venv "$V"
"$V/bin/pip" install --quiet "aqtinstall==$AQT_VERSION"
if [ "$need_base" = 1 ]; then
  "$V/bin/aqt" install-qt linux desktop "$QT_VERSION" linux_gcc_64 -O "$ROOT"
fi
if [ "$need_qsb" = 1 ]; then
  # --noarchives adds this module to the folder and leaves the base packages alone.
  "$V/bin/aqt" install-qt linux desktop "$QT_VERSION" linux_gcc_64 -O "$ROOT" -m qtshadertools --noarchives
fi
rm -rf "$V"
