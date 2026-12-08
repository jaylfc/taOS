#!/usr/bin/env bash
# Test script for check_ldd_carrying function
# Tests exact soname matching for carried libraries

set -euo pipefail

PREFIX="/opt/taos/compositor"
ROOT="$PREFIX"

check_ldd_carrying() {
  local prefix="$1"
  local -a carried=(
    "libwayland-server.so.0"
    "libwayland-client.so.0"
    "libwayland-cursor.so.0"
    "libwayland-egl.so.1"
    "libdrm.so.2"
    "libpixman-1.so.0"
    "libwlroots-0.20.so"
    "libscenefx-0.5.so"
  )
  local ldd_output
  ldd_output=$(cat)
  local bad=0
  while IFS= read -r line; do
    local libname="${line%%=>*}"
    libname="$(echo "$libname" | xargs)"
    local in_allowed=0
    for cl in "${carried[@]}"; do
      if [ "$libname" = "$cl" ]; then
        in_allowed=1
        break
      fi
    done
    if [ "$in_allowed" -eq 0 ]; then
      continue
    fi
    if echo "$line" | grep -qF "=> not found"; then
      bad=1
      echo "$line" >&2
      continue
    fi
    if echo "$line" | grep -qF "=> $prefix/" || echo "$line" | grep -qF "=> $ROOT/"; then
      continue
    fi
    bad=1
    echo "$line" >&2
  done <<< "$ldd_output"
  return $bad
}

export -f check_ldd_carrying

run_test() {
  local ldd_input="$1"
  local expected="$2"
  local actual=0
  local output
  output=$(printf '%s\n' "$ldd_input" | bash -c '
    PREFIX="/opt/taos/compositor"
    ROOT="$PREFIX"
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

echo "=== Test (a): libdrm_amdgpu.so.1 => /usr/lib/libdrm_amdgpu.so.1 plus inside PREFIX: must PASS ==="
run_test 'libdrm_amdgpu.so.1 => /usr/lib/libdrm_amdgpu.so.1
libwayland-server.so.0 => /opt/taos/compositor/lib/wayland-server.so.0' 0 || true

echo ""
echo "=== Test (b): libdrm.so.2 => /usr/lib/libdrm.so.2: must FAIL ==="
run_test 'libdrm.so.2 => /usr/lib/libdrm.so.2' 1 || true

echo ""
echo "=== Test (c): libscenefx-0.5.so => not found: must FAIL ==="
run_test 'libscenefx-0.5.so => not found' 1 || true

echo ""
echo "=== Test (d): libwlroots-0.20.so resolving inside staged ROOT: must PASS ==="
run_test 'libwlroots-0.20.so => /opt/taos/compositor/lib/libwlroots-0.20.so' 0 || true
