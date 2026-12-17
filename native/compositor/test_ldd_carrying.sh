#!/usr/bin/env bash
# Test script for check_ldd_carrying function
# Tests exact soname matching for carried libraries
# Sources check_ldd_carrying from ldd_carrying.sh (single point of definition)

set -euo pipefail

PREFIX="${PREFIX:-/opt/taos/compositor}"
export PREFIX
ROOT="${PREFIX}"
export ROOT

# Source the shared function and list (single point of definition)
. "$(dirname "$0")/ldd_carrying.sh"
export -f check_ldd_carrying

run_test() {
  local ldd_input="$1"
  local expected="$2"
  local actual=0
  local output
  output=$(printf '%s\n' "$ldd_input" | bash -c '
    check_ldd_carrying "$PREFIX"
    exit $?
  ' 2>&1) || actual=$?
  if [ "$actual" -ne "$expected" ]; then
    echo "FAIL: test expected exit code $expected, got $actual"
    echo "  input: $ldd_input"
    if [ -n "$output" ]; then
      echo "  output: $output"
    fi
    return 1
  fi
  echo "PASS: exit code $actual (expected $expected)"
  return 0
}

echo "=== Test (a): libdrm_amdgpu.so.1 => /usr/lib/libdrm_amdgpu.so.1 plus every carried library inside PREFIX: must PASS ==="
run_test 'libdrm_amdgpu.so.1 => /usr/lib/libdrm_amdgpu.so.1
libwayland-server.so.0 => /opt/taos/compositor/lib/wayland-server.so.0
libwayland-client.so.0 => /opt/taos/compositor/lib/wayland-client.so.0
libwayland-cursor.so.0 => /opt/taos/compositor/lib/wayland-cursor.so.0
libwayland-egl.so.1 => /opt/taos/compositor/lib/wayland-egl.so.1
libdrm.so.2 => /opt/taos/compositor/lib/libdrm.so.2
libpixman-1.so.0 => /opt/taos/compositor/lib/libpixman-1.so.0
libwlroots-0.20.so => /opt/taos/compositor/lib/libwlroots-0.20.so
libscenefx-0.5.so => /opt/taos/compositor/lib/libscenefx-0.5.so' 0 || true

echo ""
echo "=== Test (b): libdrm.so.2 => /usr/lib/libdrm.so.2: must FAIL ==="
run_test 'libdrm.so.2 => /usr/lib/libdrm.so.2' 1 || true

echo ""
echo "=== Test (c): libscenefx-0.5.so => not found: must FAIL ==="
run_test 'libscenefx-0.5.so => not found' 1 || true

echo ""
echo "=== Test (d): libwlroots-0.20.so resolving inside staged ROOT: must PASS ==="
run_test 'libwlroots-0.20.so => /opt/taos/compositor/lib/libwlroots-0.20.so' 0 || true