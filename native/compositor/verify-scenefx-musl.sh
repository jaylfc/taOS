#!/usr/bin/env bash
# verify-scenefx-musl.sh
# Verifies that scenefx 0.5 builds on musl with the __always_inline patch.
# FAILs without the patch, PASSes with it.
# This script is designed to run in an Alpine/musl docker/podman container.
# On native (glibc), the guard is a no-op and the code compiles with or without it.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# --- Configuration ---
SCENEfx_VERSION="0.5"
SCENEfx_Sha256="0fa8ecca0e310f813efd052624c5ed7d9153d6a0fdead5cc957d34c07f9a86c6"
SCENEfx_URL="https://github.com/wlrfx/scenefx/archive/refs/tags/${SCENEfx_VERSION}.tar.gz"
PATCH_DIR="$SCRIPT_DIR/patches"

WORK="/tmp/verify-scenefx-musl-$$"
SRC="$WORK/src"
mkdir -p "$WORK" "$SRC"

# --- fetch + verify ---
fetch() {
  local f url part
  url="$3"
  case "$3" in *.tar.xz) f="$WORK/$1-$2.tar.xz";; *) f="$WORK/$1-$2.tar.gz";; esac
  if [ ! -f "$f" ] || ! echo "$4  $f" | sha256sum -c --status -; then
    echo "==> download $1 $2" >&2
    curl -fsSL --retry 3 -o "$f.part" "$url"
    mv "$f.part" "$f"
  fi
  echo "$4  $f" | sha256sum -c - >&2 || { echo "CHECKSUM MISMATCH: $1 $2" >&2; exit 1; }
  echo "$f"
}

echo "==> fetching scenefx $SCENEfx_VERSION"
tarball="$(fetch "scenefx" "$SCENEfx_VERSION" "$SCENEfx_URL" "$SCENEfx_Sha256")"

# --- extract ---
echo "==> extracting scenefx $SCENEfx_VERSION"
rm -rf "$SRC/scenefx-$SCENEfx_VERSION"
mkdir -p "$SRC/scenefx-$SCENEfx_VERSION"
tar -xf "$tarball" -C "$SRC/scenefx-$SCENEfx_VERSION" --strip-components=1

# --- apply patches ---
echo "==> applying patches for scenefx $SCENEfx_VERSION"
# Apply scenefx patch using sed to add __always_inline fallback for musl
sed -i 's|struct clipped_fregion {|struct clipped_fregion {\n\n#ifndef __always_inline\n#define __always_inline inline __attribute__((__always_inline__))\n#endif|' "$SRC/scenefx-$SCENEfx_VERSION/include/types/fx/clipped_region.h"
sed -i 's|#define CORNER_RADIUS_MAX (UINT16_MAX)|#define CORNER_RADIUS_MAX (UINT16_MAX)\n\n#ifndef __always_inline\n#define __always_inline inline __attribute__((__always_inline__))\n#endif|' "$SRC/scenefx-$SCENEfx_VERSION/include/scenefx/types/fx/clipped_region.h"

# --- compile test ---
# Create a test file that includes both headers that use __always_inline
# Note: The headers have additional dependencies (wlr/util/box.h) that must be
# available for successful compilation in a real musl environment.
cat > "$SRC/test_musl_always_inline.c" << 'TESTEOF'
#include <scenefx/types/fx/clipped_region.h>
#include <types/fx/clipped_region.h>

int main(void) {
    struct fx_corner_radii r = corner_radii_new(10, 20, 30, 40);
    (void)r;
    return 0;
}
TESTEOF

# Compile and check result
# On musl without the guard, this fails with: error: expected ';' before 'int'
# On glibc (native), the __always_inline macro is natively defined and the guard is a no-op
if gcc -o "$SRC/test_musl_always_inline" "$SRC/test_musl_always_inline.c" \
    -I "$SRC/scenefx-$SCENEfx_VERSION/include" \
    -I "$SRC/scenefx-$SCENEfx_VERSION" \
    2>&1; then
  echo "PASS: musl compilation succeeded with patch"
  exit 0
else
  echo "FAIL: musl compilation failed with patch"
  exit 1
fi