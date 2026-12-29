#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Tiny test helpers shared by the native/kwin shell tests.
# In another shell BASH_SOURCE is empty and KWIN_DIR would be "/": tree_copy then copied the whole computer.
[ -n "${BASH_VERSION:-}" ] || { echo "run this test with bash, not sh" >&2; exit 2; }
KWIN_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
[ -f "$KWIN_DIR/check-static.sh" ] || { echo "native/kwin not found from $0" >&2; exit 2; }
FAILED=0
PASSED=0
pass() { PASSED=$((PASSED + 1)); echo "ok   $1"; }
fail() { FAILED=$((FAILED + 1)); echo "FAIL $1: $2"; }
# check NAME CMD...: ok when the command succeeds.
check() { local name=$1; shift; local out; if out=$("$@" 2>&1); then pass "$name"; else fail "$name" "$(printf '%s' "$out" | head -n 8 | tr '\n' ' ')"; fi; }
# check_fails NAME CMD...: ok when the command fails (the red proof of a gate).
check_fails() { local name=$1; shift; if "$@" >/dev/null 2>&1; then fail "$name" "expected the gate to fail, it passed"; else pass "$name"; fi; }
finish() { echo "-- $PASSED passed, $FAILED failed"; [ "$FAILED" -eq 0 ]; }
scratch() { mktemp -d "${TMPDIR:-/tmp}/taos-kwin-test.XXXXXX"; }
