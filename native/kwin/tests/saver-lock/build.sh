#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# build.sh OUTDIR: builds OUTDIR/taos-saver-proof. Needs gcc, libwayland-dev, libwayland-bin,
# wayland-protocols and plasma-wayland-protocols.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:?usage: build.sh OUTDIR}
mkdir -p "$out/gen"
gen() { # XML NAME
    wayland-scanner client-header "$1" "$out/gen/$2-client.h"
    wayland-scanner private-code "$1" "$out/gen/$2.c"
}
gen /usr/share/plasma-wayland-protocols/kde-lockscreen-overlay-v1.xml lockscreen-overlay
gen "$here/wlr-layer-shell-unstable-v1.xml" wlr-layer-shell
gen /usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml xdg-shell
gen /usr/share/wayland-protocols/unstable/idle-inhibit/idle-inhibit-unstable-v1.xml idle-inhibit
cc -O2 -Wall -Wextra -Wno-unused-parameter -Wno-missing-field-initializers -I"$out/gen" -o "$out/taos-saver-proof" \
    "$here/probe.c" "$out/gen/lockscreen-overlay.c" "$out/gen/wlr-layer-shell.c" "$out/gen/xdg-shell.c" \
    "$out/gen/idle-inhibit.c" -lwayland-client
