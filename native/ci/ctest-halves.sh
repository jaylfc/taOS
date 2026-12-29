#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Runs the tests of several build folders in two halves side by side: every second test in each half, one
# after another within a half. Each half has its own runtime, cache, config, data and temp folders, so that no
# test sees another one's files. Every test runs exactly once; a failure in either half fails the script.
#   native/ci/ctest-halves.sh <build>[:<label to leave out>] ...
set -uo pipefail
[ $# -gt 0 ] || { echo "usage: ctest-halves.sh <build>[:<label to leave out>] ..." >&2; exit 2; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

numbers() { # <build>[:<label to leave out>]: the numbers of its tests, one per line
  local build=${1%%:*} left=()
  [ "$1" = "$build" ] || left=(-LE "^${1#*:}\$")
  ctest --test-dir "$build" -N "${left[@]}" | sed -nE 's/^ *Test +#([0-9]+):.*/\1/p'
}

half() { # 1 or 2, then the builds
  local n=$1 rc=0 spec build mine; shift
  local home="$work/home$n"
  mkdir -p "$home"/{run,cache,config,data,tmp}; chmod 700 "$home/run"
  export XDG_RUNTIME_DIR="$home/run" XDG_CACHE_HOME="$home/cache" XDG_CONFIG_HOME="$home/config" \
         XDG_DATA_HOME="$home/data" TMPDIR="$home/tmp"
  for spec in "$@"; do
    build=${spec%%:*}
    mine=$(numbers "$spec" | awk -v n="$n" 'NR % 2 == n % 2' | paste -sd,)
    echo "== $build, half $n"
    [ -n "$mine" ] || continue   # a folder with one test has none for the second half
    # Exact numbers: with a step (-I 2,,2) ctest runs the only test of a folder in both halves.
    ctest --test-dir "$build" --output-on-failure -j1 -I "0,0,0,$mine" || rc=1
  done
  return $rc
}

half 1 "$@" >"$work/1.log" 2>&1 & one=$!
half 2 "$@" >"$work/2.log" 2>&1 & two=$!
rc=0
wait $one || rc=1
wait $two || rc=1
cat "$work/1.log" "$work/2.log"

# Every test once, or this is not a test run.
want=0
for spec in "$@"; do
  count=$(numbers "$spec" | wc -l)
  [ "$count" -gt 0 ] || { echo "no tests in ${spec%%:*}" >&2; rc=1; }
  want=$((want + count))
done
got=$(cat "$work/1.log" "$work/2.log" | grep -cE '^ *[0-9]+/[0-9]+ +Test +#[0-9]+:')
echo "tests: $got of $want ran"
[ "$got" -eq "$want" ] && [ "$want" -gt 0 ] || { echo "not every test ran" >&2; rc=1; }
exit $rc
