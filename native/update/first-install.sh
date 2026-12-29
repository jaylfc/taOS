#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# first-install.sh <taos-update.deb> <commit>: put the updater on a desktop that lacks it and run its normal,
# verified install once, of exactly that commit (all 40 characters) and no other. Run as root (for example over ssh).
# Asks nothing. The last line is "RESULT: ...".
# When it fails the desktop runs what it ran before, and the taos-update package is removed again if this run added
# it. Packages apt added for it (cosign, a password window and what those need) stay installed.
set -u
deb=${1:-}
expected=${2:-}
say() { echo "first-install: $*"; }
done_=0
result() { done_=1; echo "RESULT: $*"; }
fail() { result "failed: $*"; exit 1; }
trap '[ "$done_" -eq 1 ] || echo "RESULT: failed: the installer stopped unexpectedly; run it again"' EXIT
[ "$(id -u)" -eq 0 ] || fail "run this as root; nothing was changed"
[ $# -eq 2 ] && [ ${#expected} -eq 40 ] && case $expected in *[!0-9a-f]*) false ;; esac ||
    fail "usage: first-install.sh <taos-update.deb> <commit of the build to install, 40 characters>; nothing was changed"
[ -f "$deb" ] || fail "no such package file: '$deb'; nothing was changed"
# a unit of its own, so a dropped ssh connection cannot stop it half way
if ! grep -q 'taos-update-first.service' /proc/self/cgroup 2>/dev/null; then
    self=$(readlink -f "$0")
    done_=1     # the run in the unit reports
    exec systemd-run --unit=taos-update-first --wait --pipe --collect --quiet /bin/sh "$self" "$(readlink -f "$deb")" "$expected"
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
        apt-get remove -y -o DPkg::Lock::Timeout=120 taos-update </dev/null >/dev/null 2>&1
        say "the desktop runs what it ran before; packages apt added for taos-update stay installed"
    fi
}
apt_install() {
    apt-get "$@" install -y --no-remove --no-install-recommends -o DPkg::Lock::Timeout=120 \
        -o Dpkg::Options::=--force-confold "$deb" </dev/null
}
apt-get update </dev/null >/dev/null 2>&1 || say "the package lists could not be refreshed; trying with the ones there are"
say "what apt means to do:"
apt_install -s || fail "apt cannot install the taos-update package; nothing was changed"
apt_install -q || fail "the taos-update package did not install"
offer=$("$program" check) || { undo; fail "the check did not run; the desktop is unchanged"; }
set -- $(printf '%s' "$offer" | python3 -I -c 'import json,sys
a = json.load(sys.stdin)
print(a["state"], (a["offer"] or {}).get("commit", "-"), a["message"])')
state=${1:-unreadable} commit=${2:--}
[ $# -ge 2 ] && shift 2
case $state in
    up-to-date)
        now=$("$program" status | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["installed"] or "-")')
        [ "$now" = "$(printf '%.7s' "$expected")" ] && { result "already up to date"; exit 0; }
        undo; fail "the desktop runs $now and nothing newer is offered, not the expected $expected" ;;
    available) ;;
    *) undo; fail "nothing can be installed ($state: $*); the desktop is unchanged" ;;
esac
[ "$commit" = "$expected" ] ||
    { undo; fail "the build offered is $commit, not the expected $expected; the desktop is unchanged"; }
say "installing $commit"
if "$program" install "$commit"; then
    result "installed $commit"
    exit 0
fi
undo
fail "the update did not go through (reason above); the desktop runs what it ran before"
