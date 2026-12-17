#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# An installed app must never point into a build directory: install-apps.sh --runpath rewrites the RUNPATH of each binary
# it puts in place. Run as a real process on a real ELF file linked with a build-directory RUNPATH.
# Usage: test-install-runpath.sh <install-apps.sh>
set -u
INSTALL=${1:?path to install-apps.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/taos-runpath-test.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
fail=0
printf 'int main(void){return 0;}\n' >"$T/m.c"
mkdir -p "$T/bin"
cc -o "$T/bin/taos-session" "$T/m.c" -Wl,--enable-new-dtags,-rpath,/srv/build/build-directory-of-the-apps/taosqt-foundation/taosqt:/srv/qt/6.12.0/gcc_64/lib || { echo "no C compiler" >&2; exit 77; }
rp() { readelf -d "$1" | sed -n 's/.*RUNPATH.*\[\(.*\)\]/\1/p'; }
cp "$T/bin/taos-session" "$T/bin/taos-dashboard"
[ "$(rp "$T/bin/taos-session")" = /srv/build/build-directory-of-the-apps/taosqt-foundation/taosqt:/srv/qt/6.12.0/gcc_64/lib ] || { echo "FAIL - test binary has no build RUNPATH"; exit 1; }
sh "$INSTALL" "$T/prefix" --app-dir "$T/app" --bin-dir "$T/bin" --no-icon-cache --runpath '$ORIGIN/../lib:$ORIGIN/../../qt/lib' >"$T/out" 2>&1 \
    || { echo "FAIL - install-apps.sh --runpath failed"; cat "$T/out"; exit 1; }
got=$(rp "$T/app/bin/taos-session")
if [ "$got" = '$ORIGIN/../lib:$ORIGIN/../../qt/lib' ]; then echo "ok   - installed binary has a RUNPATH relative to itself"; else echo "FAIL - installed RUNPATH is [$got]"; fail=1; fi
case $got in */home/*) echo "FAIL - RUNPATH still points into a home"; fail=1 ;; esac
# the build tree's own copy is untouched (only the installed copy is rewritten)
[ "$(rp "$T/bin/taos-session")" = /srv/build/build-directory-of-the-apps/taosqt-foundation/taosqt:/srv/qt/6.12.0/gcc_64/lib ] && echo "ok   - the build copy is left as built" || { echo "FAIL - build copy changed"; fail=1; }
exit $fail
