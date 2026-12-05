#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Verifies that the carried scenefx patches make scenefx 0.5 headers compile in a musl
# environment, where __always_inline is not defined. Unpacks the pinned scenefx tarball
# (checksum-verified as build.sh does), applies the carried scenefx patches, then compiles
# a one-line C translation unit including each header that uses __always_inline with gcc in
# an alpine (musl) container.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${WORK:-$(mktemp -d "${TMPDIR:-/tmp}/scenefx-musl.XXXXXX")}"
KEEP_WORK="${KEEP_WORK:-0}"
cleanup() { [ "$KEEP_WORK" = "1" ] || rm -rf "$WORK"; }
trap cleanup EXIT

RUNTIME=""
for r in docker podman; do
  if command -v "$r" >/dev/null 2>&1 && "$r" info >/dev/null 2>&1; then RUNTIME="$r"; break; fi
done

# Pinned source, must match build.sh.
NAME="scenefx"
VER="0.5"
URL="https://github.com/wlrfx/scenefx/archive/refs/tags/0.5.tar.gz"
SHA="0fa8ecca0e310f813efd052624c5ed7d9153d6a0fdead5cc957d34c07f9a86c6"

DL="$WORK/dl"; SRC="$WORK/src"
mkdir -p "$DL" "$SRC"
TARBALL="$DL/$NAME-$VER.tar.gz"

if [ ! -f "$TARBALL" ] || ! echo "$SHA  $TARBALL" | sha256sum -c --status -; then
  echo "==> download $NAME $VER" >&2
  curl -fsSL --retry 3 -o "$TARBALL.part" "$URL"
  mv "$TARBALL.part" "$TARBALL"
fi
echo "$SHA  $TARBALL" | sha256sum -c - >&2

rm -rf "$SRC/$NAME-$VER"
mkdir -p "$SRC/$NAME-$VER"
tar -xf "$TARBALL" -C "$SRC/$NAME-$VER" --strip-components=1

# Apply carried scenefx patches (same mechanism as build.sh).
PATCHES=(
  "scenefx|patches/scenefx-0.5-musl-always-inline.patch|6abde7ea0c76b98b758efd990a54607cb5514060148fe680e7a5ac0a9e19a29c"
)
APPLIED=0
for p in "${PATCHES[@]}"; do
  IFS='|' read -r pname pfile psha <<<"$p"
  [ "$pname" = "$NAME" ] || continue
  ppath="$HERE/$pfile"
  if [ ! -f "$ppath" ]; then
    echo "==> scenefx patch not present: $pfile (skipping apply)" >&2
    continue
  fi
  echo "$psha  $ppath" | sha256sum -c --status - || { echo "PATCH CHECKSUM MISMATCH: $pfile" >&2; exit 1; }
  echo "==> patch $NAME: $pfile" >&2
  patch -p1 -d "$SRC/$NAME-$VER" < "$ppath"
  APPLIED=1
done
echo "==> scenefx patches applied: $APPLIED" >&2

# Compile a one-line C file including each header that uses __always_inline.
# The compile runs in an alpine (musl) container; musl does not define __always_inline.
cat > "$WORK/check.c" <<'C'
#include "include/scenefx/types/fx/clipped_region.h"
#include "include/types/fx/clipped_region.h"
int main(void) { return 0; }
C

# Stub the wlroots/type headers the two headers pull in, so the check isolates the
# __always_inline macro gap rather than wlroots availability.
mkdir -p "$WORK/stub/wlr/util" "$WORK/stub/scenefx/types/fx"
cat > "$WORK/stub/wlr/util/box.h" <<'H'
#ifndef WLR_UTIL_BOX_H
#define WLR_UTIL_BOX_H
#include <stdbool.h>
#include <stdint.h>
struct wlr_box { int x; int y; int width; int height; };
static inline bool wlr_box_empty(const struct wlr_box *box) {
	return box == 0 || box->width <= 0 || box->height <= 0;
}
#endif
H
# The internal header includes the public one via <scenefx/types/fx/clipped_region.h>;
# provide that name pointing at the source's public header.
cp "$SRC/$NAME-$VER/include/scenefx/types/fx/clipped_region.h" "$WORK/stub/scenefx/types/fx/clipped_region.h"
mkdir -p "$WORK/stub/types/fx"
cp "$SRC/$NAME-$VER/include/types/fx/clipped_region.h" "$WORK/stub/types/fx/clipped_region.h"

run_in_musl() {
  if [ -n "$RUNTIME" ]; then
    "$RUNTIME" run --rm \
      -v "$WORK/check.c:/work/check.c:ro" \
      -v "$SRC/$NAME-$VER/include:/work/include:ro" \
      -v "$WORK/stub:/work/stub:ro" \
      alpine:3.20 \
      sh -ec 'apk add --no-cache build-base >/dev/null && gcc -c -I/work/stub -I/work/include -o /tmp/check.o /work/check.c'
    return $?
  fi
  # Fallback: alpine minirootfs + unshare/chroot (real musl gcc, no container daemon).
  local root="$WORK/rootfs"
  local mini="$DL/alpine-minirootfs-3.20.3-x86_64.tar.gz"
  local apk="$DL/apk.static"
  local mini_url="https://dl-cdn.alpinelinux.org/alpine/v3.20/releases/x86_64/alpine-minirootfs-3.20.3-x86_64.tar.gz"
  local apk_url="https://gitlab.alpinelinux.org/api/v4/projects/5/packages/generic/v2.14.4/x86_64/apk.static"
  local mini_sha="d4e6fd67dcf75e40c451560ac7265166c2b72a0f38ddc9aae756a7de3d1efa0c"
  echo "==> no docker/podman; using alpine minirootfs + unshare/chroot (musl)" >&2
  [ -f "$mini" ] || curl -fsSL --retry 3 -o "$mini" "$mini_url"
  echo "$mini_sha  $mini" | sha256sum -c - >&2
  [ -f "$apk" ] || curl -fsSL --retry 3 -o "$apk" "$apk_url"
  chmod +x "$apk"
  mkdir -p "$root"
  tar -xf "$mini" -C "$root"
  "$apk" --root "$root" --initdb --allow-untrusted -X https://dl-cdn.alpinelinux.org/alpine/v3.20/main add --no-cache build-base >/dev/null 2>&1 || true
  mkdir -p "$root/work"
  cp "$WORK/check.c" "$root/work/check.c"
  cp -r "$SRC/$NAME-$VER/include" "$root/work/include"
  cp -r "$WORK/stub" "$root/work/stub"
  unshare -rm --propagation private /usr/sbin/chroot "$root" /usr/bin/gcc -c -I/work/stub -I/work/include -o /tmp/check.o /work/check.c
}

set +e
run_in_musl
rc=$?
set -e

if [ "$rc" -ne 0 ]; then
  echo "FAILED verify-scenefx-musl.sh - scenefx headers do not compile on musl (rc=$rc)" >&2
  exit 1
fi
echo "ok: scenefx headers compile on musl (1 passed)"
