#!/bin/sh
# Run by distro/build-debs.sh from the repository root with the package copy's path as $1; not part of
# the package. Puts the files that live elsewhere in the repository into the package, so the repository
# keeps ONE copy of each:
#   native/kwin                         -> /opt/taos/kwin (through its own install.sh)
#   native/kwin/session/taos-kwin.desktop -> the Wayland session entry
#   native/shell/greeter/taos-greeter-session -> the greeter wrapper greetd runs
# The compiled wallpaper layer (bin/taos-kwin-swaybg) is not packaged: native/kwin/swaybg/build.sh builds it.
set -eu
stage=${1:?usage: stage.sh STAGE_DIR}
sh native/kwin/install.sh --destdir "$stage" >/dev/null
mkdir -p "$stage/usr/share/wayland-sessions" "$stage/usr/lib/taos/desktop-session"
cp native/kwin/session/taos-kwin.desktop "$stage/usr/share/wayland-sessions/taos-kwin.desktop"
chmod 0644 "$stage/usr/share/wayland-sessions/taos-kwin.desktop"
cp native/shell/greeter/taos-greeter-session "$stage/usr/lib/taos/desktop-session/greeter-native"
chmod 0755 "$stage/usr/lib/taos/desktop-session/greeter-native"
# nothing a test or a local run left behind goes into the package
find "$stage/usr/lib/taos" -name __pycache__ -type d -exec rm -rf {} +
