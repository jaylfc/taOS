#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# first-install.sh <taos-update.deb>: put the updater on a desktop that lacks it and run its normal, verified
# install once. Run as root (for example over ssh). Asks nothing. The last line is "RESULT: ...".
# When it fails the desktop is left as it was, and the taos-update package is removed again if this run added it.
set -u
deb=${1:-}
say() { echo "first-install: $*"; }
fail() { echo "RESULT: failed: $*"; exit 1; }
[ "$(id -u)" -eq 0 ] || fail "run this as root; nothing was changed"
[ -f "$deb" ] || fail "no such package file: '$deb'; nothing was changed"
# a unit of its own, so a dropped ssh connection cannot stop it half way
if ! grep -q 'taos-update-first.service' /proc/self/cgroup 2>/dev/null; then
    self=$(readlink -f "$0")
    exec systemd-run --unit=taos-update-first --wait --pipe --collect --quiet /bin/sh "$self" "$(readlink -f "$deb")"
fi
export DEBIAN_FRONTEND=noninteractive
program=/usr/lib/taos/update/taos-desktop-update
had=0
[ "$(dpkg-query -W -f '${db:Status-Status}' taos-update 2>/dev/null)" = installed ] && had=1
undo() { [ "$had" -eq 1 ] || { say "removing taos-update again"; apt-get remove -y taos-update </dev/null >/dev/null 2>&1; }; }
apt-get install -y --no-remove -o Dpkg::Options::=--force-confold "$deb" </dev/null || fail "the taos-update package did not install"
offer=$("$program" check) || { undo; fail "the check did not run; the desktop is unchanged"; }
set -- $(printf '%s' "$offer" | python3 -I -c 'import json,sys
a = json.load(sys.stdin)
print(a["state"], (a["offer"] or {}).get("commit", "-"), a["message"])')
state=$1 commit=$2
shift 2
case $state in
    up-to-date) echo "RESULT: already up to date"; exit 0 ;;
    available) ;;
    *) undo; fail "nothing can be installed ($state: $*); the desktop is unchanged" ;;
esac
say "installing $commit"
if "$program" install "$commit"; then
    echo "RESULT: installed $commit"
    exit 0
fi
undo
fail "the update did not go through (reason above); the desktop is as it was"
