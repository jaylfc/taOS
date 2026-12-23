#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# first-install.sh <taos-update.deb>: put the updater on a desktop that lacks it and run its normal, verified
# install once. Run as root (for example over ssh). Asks nothing. The last line is "RESULT: ...".
# When it fails the desktop is left as it was, and the taos-update package is removed again if this run added it.
set -u
deb=${1:-}
say() { echo "first-install: $*"; }
done_=0
result() { done_=1; echo "RESULT: $*"; }
fail() { result "failed: $*"; exit 1; }
trap '[ "$done_" -eq 1 ] || echo "RESULT: failed: the installer stopped unexpectedly; run it again"' EXIT
[ "$(id -u)" -eq 0 ] || fail "run this as root; nothing was changed"
[ -f "$deb" ] || fail "no such package file: '$deb'; nothing was changed"
# a unit of its own, so a dropped ssh connection cannot stop it half way
if ! grep -q 'taos-update-first.service' /proc/self/cgroup 2>/dev/null; then
    self=$(readlink -f "$0")
    done_=1     # the run in the unit reports
    exec systemd-run --unit=taos-update-first --wait --pipe --collect --quiet /bin/sh "$self" "$(readlink -f "$deb")"
fi
export DEBIAN_FRONTEND=noninteractive
program=/usr/lib/taos/update/taos-desktop-update
had=0
[ "$(dpkg-query -W -f '${db:Status-Status}' taos-update 2>/dev/null)" = installed ] && had=1
# never remove it while an update is half way: it holds the program that puts that right at the next start
undo() {
    [ "$had" -eq 0 ] || return 0
    if [ -e /opt/taos/current ] || [ -e /var/lib/taos-update/journal.json ]; then
        say "taos-update is kept: it is needed to finish putting the desktop back (it does so at the next start)"
    else
        say "removing taos-update again"
        apt-get remove -y taos-update </dev/null >/dev/null 2>&1
    fi
}
apt-get update </dev/null >/dev/null 2>&1 || say "the package lists could not be refreshed; trying with the ones there are"
apt-get install -y --no-remove -o Dpkg::Options::=--force-confold "$deb" </dev/null || fail "the taos-update package did not install"
offer=$("$program" check) || { undo; fail "the check did not run; the desktop is unchanged"; }
set -- $(printf '%s' "$offer" | python3 -I -c 'import json,sys
a = json.load(sys.stdin)
print(a["state"], (a["offer"] or {}).get("commit", "-"), a["message"])')
state=${1:-unreadable} commit=${2:--}
[ $# -ge 2 ] && shift 2
case $state in
    up-to-date) result "already up to date"; exit 0 ;;
    available) ;;
    *) undo; fail "nothing can be installed ($state: $*); the desktop is unchanged" ;;
esac
say "installing $commit"
if "$program" install "$commit"; then
    result "installed $commit"
    exit 0
fi
undo
fail "the update did not go through (reason above); the desktop runs what it ran before"
