#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Stub-harness test for the tsk-udt73f invisible resize margin patch.
#
# This is the RED/GREEN unit test the card asks for, runnable on ANY host (no DRM
# render node, no compositor needed): it compiles the real find_edge /
# find_resize_edge geometry (verbatim from swayfx 0.6.1 sway/input/seatop_default.c)
# against minimal stubs and asserts the resize hit-test behaviour.
#
#   stock build  (find-edge-stock.inc)   => RED: frameless csd windows get no edge
#   patched build (find-edge-patched.inc) => GREEN: the margin band is grabbable
#
# Exit 0 only when stock is RED (proves the defect is real) AND patched is GREEN
# (proves the patch fixes it). This complements verify-resize-margin.sh, which
# needs a live compositor with a render node for the drag + screenshot checks.
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
CC="${CC:-gcc}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail=0

echo "== RED: stock find_edge/find_resize_edge (expect failures on csd windows) =="
"$CC" -DFIND_EDGE_STOCK -o "$TMP/h_stock" \
	-I"$HERE" "$HERE/test-resize-margin.c"
if "$TMP/h_stock"; then
	echo "UNEXPECTED: stock build passed; the defect it is meant to expose is not reproduced"
	fail=1
else
	echo "ok: stock build is RED (csd/none windows have no resize edge)"
fi

echo
echo "== GREEN: patched find_edge/find_resize_edge (expect all pass) =="
"$CC" -DFIND_EDGE_PATCHED -o "$TMP/h_patched" \
	-I"$HERE" "$HERE/test-resize-margin.c"
if "$TMP/h_patched"; then
	echo "ok: patched build is GREEN (margin band + corners grabbable)"
else
	echo "FAIL: patched build did not pass every case"
	fail=1
fi

echo
if [ "$fail" -eq 0 ]; then
	echo "resize-margin stub test: PASS (stock RED, patched GREEN)"
else
	echo "resize-margin stub test: FAIL"
fi
exit "$fail"
