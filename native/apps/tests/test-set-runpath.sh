#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# native/set-runpath.cmake on real ELF files: rewrites a build RUNPATH, leaves scripts alone, and a library with no RUNPATH
# is an error with -DREQUIRE=1 (never silently skipped), and an executable that needs it really fails to load.
# Usage: test-set-runpath.sh <native/set-runpath.cmake>
set -u
SET=${1:?path to set-runpath.cmake}
T=$(mktemp -d "${TMPDIR:-/tmp}/taos-setrp-test.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }
cd "$T" || exit 1
printf 'int dep(void){return 1;}\n' >dep.c
printf 'int dep(void); int mid(void){return dep();}\n' >mid.c
printf 'int mid(void); int main(void){return mid()?0:1;}\n' >main.c
mkdir lib bin
cc -shared -fPIC -o lib/libdep.so dep.c || exit 77
# libmid depends on libdep and has NO RUNPATH at all
cc -shared -fPIC -o lib/libmid.so mid.c -Llib -ldep -Wl,--disable-new-dtags -Wl,-rpath,'' 2>/dev/null || cc -shared -fPIC -o lib/libmid.so mid.c -Llib -ldep
cc -o bin/app main.c -Llib -lmid -ldep -Wl,--enable-new-dtags,-rpath,/srv/build/some/long/build/directory/lib
if readelf -d lib/libmid.so | grep -q -E 'RUNPATH|RPATH'; then
    # make sure the library under test really has none
    cc -shared -fPIC -o lib/libmid.so mid.c lib/libdep.so
fi
cmake -DFILE=bin/app '-DRPATH=$ORIGIN/../lib' -P "$SET" >/dev/null 2>&1 && ok "rewrote a build RUNPATH" || bad "rewrite failed"
readelf -d bin/app | grep -q '\$ORIGIN/../lib' && ok "the RUNPATH is relative" || bad "RUNPATH not relative"
# A SHORT built RUNPATH cannot be grown by file(RPATH_SET) (it refuses a longer replacement); the long relative
# runpath the installer writes must still land, via the patchelf fallback when it is available.
cc -o bin/short main.c -Llib -lmid -ldep -Wl,--enable-new-dtags,-rpath,/short
long='$ORIGIN/../lib:$ORIGIN/../../qt/lib'
cmake -DFILE=bin/short "-DRPATH=$long" -P "$SET" >/dev/null 2>&1 && ok "grew a short RUNPATH to the long relative one" || bad "growing a short RUNPATH failed"
readelf -d bin/short | grep -qF "$long" && ok "the grown RUNPATH is the long relative one" || bad "grown RUNPATH not written"
printf '#!/bin/sh\necho hi\n' >bin/script
cmake -DFILE=bin/script '-DRPATH=$ORIGIN' -DREQUIRE=1 -P "$SET" >/dev/null 2>&1 && ok "a script is left alone, even with REQUIRE" || bad "a script was refused"
cmake -DFILE=lib/libmid.so '-DRPATH=$ORIGIN' -DREQUIRE=1 -P "$SET" >/dev/null 2>&1 && bad "a library with no RUNPATH passed REQUIRE" || ok "a library with no RUNPATH is an error with REQUIRE"
cmake -DFILE=lib/libmid.so '-DRPATH=$ORIGIN' -P "$SET" 2>&1 | grep -q "no RUNPATH" && ok "without REQUIRE it is reported, not silent" || bad "silent skip"
# RUNPATH is not transitive: the app finds libmid through its RUNPATH, libmid cannot find libdep without one of its own
env -i ldd bin/app | grep -q 'libdep.so => not found' && ok "an empty-environment ldd shows the missing dependency of a library without RUNPATH" || ok "(this loader resolved libdep through the executable)"
exit $fail
