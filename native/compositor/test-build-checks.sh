#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Unit test for build.sh check 5 (carried library ldd matching).
# Feeds fixed ldd output to check_carried_ldd; no build or device required.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=build.sh
. "$HERE/build.sh"

PREFIX="/opt/taos/compositor"
ROOT="/tmp/stage$PREFIX"

pass=0
fail=0

expect_pass() {
  local name="$1" input="$2" out rc
  set +e
  out="$(printf '%s\n' "$input" | check_carried_ldd "$PREFIX" "$ROOT")"
  rc=$?
  set -e
  if [ "$rc" -eq 0 ] && [ -z "$out" ]; then
    echo "ok - $name"
    pass=$((pass + 1))
  else
    echo "FAIL - $name (expected PASS, got rc=$rc output: $(printf '%s' "$out" | tr '\n' '|'))" >&2
    fail=$((fail + 1))
  fi
}

expect_fail_line() {
  local name="$1" needle="$2" input="$3" out rc line_count
  set +e
  out="$(printf '%s\n' "$input" | check_carried_ldd "$PREFIX" "$ROOT")"
  rc=$?
  set -e
  line_count="$(printf '%s\n' "$out" | sed '/^$/d' | wc -l | tr -d ' ')"
  if [ "$rc" -ne 0 ] && [ "$line_count" -eq 1 ] && printf '%s\n' "$out" | grep -Fq "$needle"; then
    echo "ok - $name"
    pass=$((pass + 1))
  else
    echo "FAIL - $name (expected 1 failing line containing '$needle', got rc=$rc lines=$line_count output: $(printf '%s' "$out" | tr '\n' '|'))" >&2
    fail=$((fail + 1))
  fi
}

# (a) libdrm_amdgpu.so.1 resolves outside PREFIX (distro Mesa), plus every
# carried library resolves inside PREFIX. Must PASS: libdrm_amdgpu is not a
# carried soname (we build libdrm with amdgpu disabled).
expect_pass "a: non-carried libdrm_amdgpu outside PREFIX is ignored" \
"	linux-vdso.so.1 (0x00007ffea67f5000)
	libwlroots-0.20.so => $ROOT/lib/libwlroots-0.20.so (0x00007f0000000000)
	libscenefx-0.5.so => $ROOT/lib/libscenefx-0.5.so (0x00007f0000100000)
	libwayland-server.so.0 => $ROOT/lib/libwayland-server.so.0 (0x00007f0000200000)
	libwayland-client.so.0 => $ROOT/lib/libwayland-client.so.0 (0x00007f0000300000)
	libwayland-cursor.so.0 => $ROOT/lib/libwayland-cursor.so.0 (0x00007f0000400000)
	libwayland-egl.so.1 => $ROOT/lib/libwayland-egl.so.1 (0x00007f0000500000)
	libdrm.so.2 => $ROOT/lib/libdrm.so.2 (0x00007f0000600000)
	libpixman-1.so.0 => $ROOT/lib/libpixman-1.so.0 (0x00007f0000700000)
	libdrm_amdgpu.so.1 => /usr/lib/libdrm_amdgpu.so.1 (0x00007f0000800000)
	libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f0000900000)"

# (b) libdrm.so.2 resolving outside PREFIX. Must FAIL on its own line alone.
expect_fail_line "b: carried libdrm.so.2 outside PREFIX fails" \
  "libdrm.so.2 => /usr/lib/libdrm.so.2" \
"	libwlroots-0.20.so => $ROOT/lib/libwlroots-0.20.so (0x00007f0000000000)
	libscenefx-0.5.so => $ROOT/lib/libscenefx-0.5.so (0x00007f0000100000)
	libwayland-server.so.0 => $ROOT/lib/libwayland-server.so.0 (0x00007f0000200000)
	libwayland-client.so.0 => $ROOT/lib/libwayland-client.so.0 (0x00007f0000300000)
	libdrm.so.2 => /usr/lib/libdrm.so.2 (0x00007f0000600000)
	libpixman-1.so.0 => $ROOT/lib/libpixman-1.so.0 (0x00007f0000700000)
	libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f0000900000)"

# (c) libscenefx-0.5.so => not found. Must FAIL on its own line alone.
expect_fail_line "c: carried libscenefx not found fails" \
  "libscenefx-0.5.so => not found" \
"	libwlroots-0.20.so => $ROOT/lib/libwlroots-0.20.so (0x00007f0000000000)
	libscenefx-0.5.so => not found
	libwayland-server.so.0 => $ROOT/lib/libwayland-server.so.0 (0x00007f0000200000)
	libdrm.so.2 => $ROOT/lib/libdrm.so.2 (0x00007f0000600000)
	libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f0000900000)"

# (d) libwlroots-0.20.so resolving inside the staged ROOT. Must PASS.
expect_pass "d: carried libwlroots inside staged ROOT passes" \
"	libwlroots-0.20.so => $ROOT/lib/libwlroots-0.20.so (0x00007f0000000000)
	libscenefx-0.5.so => $ROOT/lib/libscenefx-0.5.so (0x00007f0000100000)
	libwayland-server.so.0 => $ROOT/lib/libwayland-server.so.0 (0x00007f0000200000)
	libdrm.so.2 => $ROOT/lib/libdrm.so.2 (0x00007f0000600000)
	libpixman-1.so.0 => $ROOT/lib/libpixman-1.so.0 (0x00007f0000700000)
	libdrm_amdgpu.so.1 => /usr/lib/libdrm_amdgpu.so.1 (0x00007f0000800000)"

echo ""
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
