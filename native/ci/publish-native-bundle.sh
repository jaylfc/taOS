#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# publish-native-bundle.sh: publish the desktop bundle together with the source archives it names.
#
#   publish-native-bundle.sh <dir>     <dir> holds taos-native-*-amd64.tar.zst, its .sha256, manifest.tsv and sources/
#
# The bundle carries GPL libraries, so it is only published with their source. opt/taos/apps/licenses/SOURCES.txt
# inside the archive names each source file and its SHA-256; every one is checked BEFORE the first release call, and
# the sources are uploaded before the bundle. Both releases that carry the bundle get them.
#
#   NATIVE_TAG           the rolling release (default native-latest)
#   NATIVE_DATED_PREFIX  the per-commit release is <prefix><short sha> (default native-)
#   PUBLISH_DRY_RUN=1    check everything and print the release calls instead of making them
set -eu
die() { echo "publish-native-bundle: $*" >&2; exit 1; }
[ $# -eq 1 ] && [ -d "$1" ] || die "usage: publish-native-bundle.sh <dir>"
bundle=$(cd "$1" && pwd)
rolling=${NATIVE_TAG:-native-latest}
prefix=${NATIVE_DATED_PREFIX:-native-}
sha=${GITHUB_SHA:-$(git rev-parse HEAD)}
short=$(git rev-parse --short "$sha" 2>/dev/null || printf '%.9s' "$sha")

set -- "$bundle"/taos-native-*-amd64.tar.zst
[ $# -eq 1 ] && [ -f "$1" ] || die "expected exactly one bundle archive in $bundle"
archive=$1
(cd "$bundle" && sha256sum -c --status "$(basename "$archive").sha256") || die "the archive does not match its .sha256"
[ -f "$bundle/manifest.tsv" ] || die "manifest.tsv is missing"

# ------------------------------------------------------------ the source offer, before anything is published
listing=$(tar --zstd -tf "$archive") || die "cannot read the archive"
sources_txt=$(tar --zstd -xOf "$archive" opt/taos/apps/licenses/SOURCES.txt 2>/dev/null) || sources_txt=""
list=$(printf '%s\n' "$sources_txt" | awk '$1 == "source" && NF == 3 {print $2, $3}')
if printf '%s\n' "$listing" | grep '^opt/taos/apps/lib/libzim\.so' >/dev/null; then
    for want in 'libzim_.*\.orig\.tar\.' 'libzim_.*\.debian\.tar\.'; do
        printf '%s\n' "$list" | grep " $want" >/dev/null || die "the bundle carries libzim but SOURCES.txt names no $want file"
    done
fi
assets=""
bad=0
while read -r sum name; do
    [ -n "$sum" ] || continue
    case $name in */*|.*|*[!A-Za-z0-9._+-]*) die "SOURCES.txt names an unexpected file: $name" ;; esac
    if [ ! -f "$bundle/sources/$name" ]; then
        echo "publish-native-bundle: source archive missing: $name" >&2; bad=1
    elif ! echo "$sum  $bundle/sources/$name" | sha256sum -c --status; then
        echo "publish-native-bundle: source archive does not match its SHA-256: $name" >&2; bad=1
    else
        assets="$assets $bundle/sources/$name"
    fi
done <<EOF
$list
EOF
[ "$bad" -eq 0 ] || die "nothing was published"

# ------------------------------------------------------------ publish
release() {
    if [ "${PUBLISH_DRY_RUN:-0}" = 1 ]; then echo "dry run: gh release $*"; else gh release "$@"; fi
}
exists() { [ "${PUBLISH_DRY_RUN:-0}" != 1 ] && gh release view "$1" >/dev/null 2>&1; }
publish() { # <tag> <title> <asset>...
    tag=$1
    title=$2
    shift 2
    exists "$tag" || release create "$tag" --prerelease --title "$title" --notes "$notes"
    # sources first: a release must never offer the bundle without them
    # shellcheck disable=SC2086
    [ -z "$assets" ] || release upload "$tag" $assets --clobber
    release upload "$tag" "$@" --clobber
    release edit "$tag" --notes "$notes"
}
dated_name="$(basename "$archive" .tar.zst)-$short.tar.zst"
cp "$archive" "$bundle/$dated_name"
(cd "$bundle" && sha256sum "$dated_name" >"$dated_name.sha256")
notes="Auto-built native desktop bundle from $sha. Relocatable /opt/taos runtime (Qt 6.12); the netinst first boot downloads native-latest, verifies the sha256 and unpacks it into /. The source archives of the GPL libraries the bundle carries are attached here (see opt/taos/apps/licenses/SOURCES.txt in the bundle)."
publish "$rolling" "Native desktop bundle (rolling)" "$archive" "$archive.sha256" "$bundle/manifest.tsv"
# the update manifest (update_manifest.py) and the session package it names, when this build has them
extra=""
for f in "$bundle/taos-desktop-session-$short.deb" "$bundle/update-manifest.json" "$bundle/update-manifest.sigstore.json"; do
    [ ! -f "$f" ] || extra="$extra $f"
done
# the per-commit release keeps each build, and its sources, downloadable
# shellcheck disable=SC2086
publish "$prefix$short" "Native desktop bundle $prefix$short" "$bundle/$dated_name" "$bundle/$dated_name.sha256" $extra
# desktops read the manifest from the rolling release, so it moves there LAST, once everything it names exists,
# and only with an attestation: an unattested build leaves the last verified manifest where it is
if [ -f "$bundle/update-manifest.sigstore.json" ]; then
    release upload "$rolling" "$bundle/update-manifest.json" "$bundle/update-manifest.sigstore.json" --clobber
fi
