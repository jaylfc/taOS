#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# fetch-source.sh: download the source package of exactly one version from Launchpad and check every file of it
# against the SHA-256 sums in its .dsc. Prints "<sha256> <file name>" for each file it left in <dir>, the .dsc
# included. Fails when any file is missing or does not match.
#
#   fetch-source.sh <source package> <version> <dir>
#
#   TAOS_SOURCE_URL  where the files are (default: Launchpad's permanent copy of every Ubuntu upload)
set -eu
die() { echo "fetch-source: $*" >&2; exit 1; }
[ $# -eq 3 ] || die "usage: fetch-source.sh <source package> <version> <dir>"
pkg=$1
version=$2
dir=$3
base=${TAOS_SOURCE_URL:-https://launchpad.net/ubuntu/+archive/primary/+sourcefiles}/$pkg/$version
dsc=${pkg}_${version#*:}.dsc
mkdir -p "$dir"

fetch() { curl -fsSL --retry 3 --retry-all-errors --max-time 300 -o "$dir/$1" "$base/$1" || die "could not download $base/$1"; }
fetch "$dsc"
grep -qx "Source: $pkg" "$dir/$dsc" || die "$dsc does not describe source package $pkg"
grep -qx "Version: $version" "$dir/$dsc" || die "$dsc does not describe version $version"
files=$(awk '/^Checksums-Sha256:/ {on=1; next} /^[^ ]/ {on=0} on && NF == 3 {print $1, $3}' "$dir/$dsc")
[ -n "$files" ] || die "$dsc lists no SHA-256 sums"
while read -r sum name; do
    case $name in */*|.*) die "$dsc names an unexpected file: $name" ;; esac
    fetch "$name"
    echo "$sum  $dir/$name" | sha256sum -c --status || die "$name does not match its SHA-256 in $dsc"
    echo "$sum $name"
done <<EOF
$files
EOF
echo "$(sha256sum "$dir/$dsc" | awk '{print $1}') $dsc"
