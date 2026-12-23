#!/usr/bin/env bash
# Install the root-owned coding sessions helper on a paired worker.
#
#   install-collector-helper.sh --hub-key HEX --worker NAME --source FILE_OR_HTTPS_URL \
#       --program FILE_OR_HTTPS_URL
#   install-collector-helper.sh --remove
#
# Run as root. It copies the helper, and the program the helper installs in
# containers (taos-session-start.pyz), into a folder only root can write, checks
# them against the checksums below, and only then puts them in place. Nothing is run
# or copied from the worker's own checkout: fetch this script and the helper
# from the release, not from the installed worker.
set -euo pipefail
PATH=/usr/sbin:/usr/bin:/sbin:/bin

HELPER_SHA256=3d3163410f30d1e88a3d7925152443845125ec10bb854e21f0caa9c0cfe519b5
PROGRAM_SHA256=39b9258bad5f8c0764f536ec86b2d8826142eaac682052ee8301b6b88094f15e
VERSION=2  # the same as in the helper; tells the worker what it can ask for
die() { echo "install-collector-helper: $*" >&2; exit 1; }

hub_key="" worker="" source="" program="" remove=0 user=taos root=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --hub-key) hub_key="${2:-}"; shift 2 ;;
        --worker) worker="${2:-}"; shift 2 ;;
        --source) source="${2:-}"; shift 2 ;;
        --program) program="${2:-}"; shift 2 ;;
        --user) user="${2:-}"; shift 2 ;;
        --root) root="${2:-}"; shift 2 ;;  # tests: install under this folder
        --remove) remove=1; shift ;;
        *) die "unknown argument: $1" ;;
    esac
done
[[ -n "$root" || "$(id -u)" == "0" ]] || die "run as root"
[[ "$user" =~ ^[a-z_][a-z0-9_-]{0,31}$ && "$user" != root ]] || die "bad --user"

bin="$root/usr/local/libexec/taos-collector-helper"
pyz="$root/usr/local/libexec/taos-session-start.pyz"
etc="$root/etc/taos/collector"
sudoers="$root/etc/sudoers.d/taos-collector-helper"
state="$root/var/lib/taos-collector-helper"

if [[ "$remove" == 1 ]]; then
    rm -f -- "$sudoers" "$sudoers.new" "$sudoers-new" "$bin" "$bin.new" \
        "$pyz" "$pyz.new" "$etc/version" "$etc/version.new" \
        "$etc/hub.pub" "$etc/hub.pub.new" "$etc/worker" "$etc/worker.new"
    echo "removed"
    exit 0
fi

[[ "$hub_key" =~ ^[0-9a-f]{64}$ ]] || die "--hub-key must be the controller's hub public key, 64 hex digits"
[[ "$worker" =~ ^[A-Za-z0-9][A-Za-z0-9-]{0,62}$ ]] || die "--worker must be the paired worker's name"
[[ -n "$source" ]] || die "--source is required"
[[ -n "$program" ]] || die "--program is required"
if [[ -z "$root" ]]; then
    for tool in /usr/bin/sudo /usr/sbin/visudo /usr/bin/openssl /usr/bin/python3 /usr/bin/incus; do
        [[ -x "$tool" ]] || die "$tool is needed and not there"
    done
    id -u "$user" >/dev/null 2>&1 || die "there is no user $user: is this a paired worker?"
fi
# the helper refuses to work below folders others can write, so say it now
for dir in "$root/etc/taos" "$etc" "$root/usr/local" "$(dirname "$bin")"; do
    [[ ! -L "$dir" ]] || die "$dir is a link"
    if [[ -d "$dir" ]]; then
        owner="$(stat -c %u "$dir")" mode="$(stat -c %a "$dir")"
        [[ "$owner" == "$(id -u)" && $((8#$mode & 8#022)) == 0 ]] \
            || die "$dir can be written by someone other than root; fix that first (chmod go-w $dir)"
    fi
done

umask 022
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
fetch() {  # name source checksum
    case "$2" in
        https://*) curl -fsSL --proto '=https' --proto-redir '=https' -o "$work/$1" "$2" ;;
        *://*) die "the $1 must be a file or an https address" ;;
        *) cp -- "$2" "$work/$1" ;;
    esac
    echo "$3  $work/$1" | sha256sum -c --status \
        || die "the $1 does not have the expected checksum; nothing was installed"
}
fetch helper "$source" "$HELPER_SHA256"
fetch program "$program" "$PROGRAM_SHA256"

run=/usr/local/libexec/taos-collector-helper
printf '%s ALL=(root) NOPASSWD: %s state, %s put, %s setup, %s address\n' \
    "$user" "$run" "$run" "$run" "$run" > "$work/sudoers"
if [[ -x /usr/sbin/visudo ]]; then
    /usr/sbin/visudo -cqf "$work/sudoers" || die "the sudoers line does not check out; nothing was installed"
fi

install -d -m 0755 "$(dirname "$bin")" "$etc" "$(dirname "$sudoers")"
install -d -m 0700 "$state"
printf '%s\n' "$hub_key" > "$work/hub.pub"
printf '%s\n' "$worker" > "$work/worker"
# copied next to the target and renamed, so there is never half a file
# (sudo skips names with a dot in sudoers.d, so a left over one does no harm)
put() {  # mode source target
    install -m "$1" "$2" "$3.new"
    mv -f -- "$3.new" "$3"
}
put 0644 "$work/hub.pub" "$etc/hub.pub"
put 0644 "$work/worker" "$etc/worker"
put 0644 "$work/program" "$pyz"
put 0755 "$work/helper" "$bin"
# last: from here the worker may run it
put 0440 "$work/sudoers" "$sudoers"
printf '%s\n' "$VERSION" > "$work/version"
put 0644 "$work/version" "$etc/version"  # says that all of it is there
if [[ -z "$root" ]]; then
    runuser -u "$user" -- test -r "$etc/hub.pub" \
        || die "$user cannot read $etc/hub.pub: check the mode of /etc/taos (0755) and run this again"
fi
echo "installed: a worker running this release picks it up within a minute; one running older code must be updated and its service restarted first"
