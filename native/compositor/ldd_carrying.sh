#!/usr/bin/env bash
# Shared: carried-library sonames and check_ldd_carrying function
# Kept in one place so build.sh and test_ldd_carrying.sh cannot drift.

carried=(
  "libwayland-server.so.0"
  "libwayland-client.so.0"
  "libwayland-cursor.so.0"
  "libwayland-egl.so.1"
  "libdrm.so.2"
  "libpixman-1.so.0"
  "libwlroots-0.20.so"
  "libscenefx-0.5.so"
)

check_ldd_carrying() {
  local prefix="$1"
  local -a carried_arr=("${carried[@]}")
  local ldd_output
  ldd_output=$(cat)
  local bad=0
  while IFS= read -r line; do
    local libname="${line%%=>*}"
    libname="$(echo "$libname" | xargs)"
    local in_allowed=0
    for cl in "${carried_arr[@]}"; do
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