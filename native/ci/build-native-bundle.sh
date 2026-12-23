#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# build-native-bundle.sh: pack an installed native desktop root into a relocatable bundle.
#
#   build-native-bundle.sh --root <staging root> --out <output dir>
#
# The staging root is what install-desktop.sh --root produced: /opt/taos (shell, apps, the Qt
# runtime), /usr/local/bin wrappers, /etc/taos/shell.env, the themes. This script packs the
# parts that travel to a target machine into one tar.zst, writes a .sha256 beside it, and a
# manifest.tsv (git SHA, Qt version, file list). The CI job (native.yml, native-bundle) runs
# this after install-desktop.sh and uploads the result to the rolling native-latest prerelease.
#
# The bundle is relocatable: every installed ELF finds its libraries through a RUNPATH relative
# to itself under /opt/taos (install-desktop.sh guarantees this), so unpacking into / on a
# Debian 13 target needs no LD_LIBRARY_PATH and no distribution Qt.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
native=$(cd "$here/.." && pwd)
repo=$(cd "$native/.." && pwd)

root=""
out=""
version=""
while [ $# -gt 0 ]; do
    case $1 in
        --root) root=${2:?}; shift 2 ;;
        --out) out=${2:?}; shift 2 ;;
        --version) version=${2:?}; shift 2 ;;
        -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
        *) echo "build-native-bundle: unknown option $1" >&2; exit 2 ;;
    esac
done
[ -n "$root" ] || { echo "build-native-bundle: --root DIR is required" >&2; exit 2; }
[ -n "$out" ] || { echo "build-native-bundle: --out DIR is required" >&2; exit 2; }
[ -d "$root" ] || { echo "build-native-bundle: $root is not a directory" >&2; exit 2; }
[ -e "$root/opt/taos" ] || { echo "build-native-bundle: $root/opt/taos is missing (run install-desktop.sh --root first)" >&2; exit 2; }
mkdir -p "$out"
out=$(cd "$out" && pwd)

# the version: explicit, else the shell CMake project version, else the git short SHA
if [ -z "$version" ]; then
    version=$(sed -n 's/^project(taos-shell VERSION \([0-9.]*\).*/\1/p' "$native/shell/CMakeLists.txt" 2>/dev/null | head -n 1)
fi
[ -n "$version" ] || version=$(git -C "$repo" rev-parse --short HEAD 2>/dev/null || echo 0.0.0)
git_sha=$(git -C "$repo" rev-parse HEAD 2>/dev/null || echo unknown)
qt_version=${TAOS_QT_VERSION:-6.12.1}

stamp=$(date -u +%Y%m%d-%H%M%S)
name="taos-native-${version}-amd64"
archive="$out/$name.tar.zst"

# the relocatable tree: everything under the root that travels to a target. /opt/taos carries the
# shell, the apps and the Qt runtime; /usr/local/bin the wrappers; /etc/taos the shell env; the
# themes and the desktop files under /usr/share and /usr/local/share.
paths=""
for p in opt/taos usr/local/bin usr/local/share usr/share/taos etc/taos; do
    [ -e "$root/$p" ] && paths="$paths $p"
done
[ -n "$paths" ] || { echo "build-native-bundle: nothing to pack under $root" >&2; exit 2; }

# refuse group/world-writable entries (symlinks excepted): they would land with unsafe permissions
bad_perm=""
for p in $paths; do
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        bad_perm="$bad_perm${bad_perm:+
}$f"
    done <<EOF
$(cd "$root" && find "$p" -not -type l \( -perm -020 -o -perm -002 \) -print)
EOF
done
if [ -n "$bad_perm" ]; then
    echo "build-native-bundle: refusing to pack group/world-writable entries:" >&2
    printf '%s\n' "$bad_perm" >&2
    exit 1
fi

# pack: one tar.zst of the relocatable paths, relative to the root so unpacking into / lands them there
tar --zstd --owner=0 --group=0 --numeric-owner -cf "$archive" -C "$root" $paths

# the checksum beside it, and the manifest
( cd "$out" && sha256sum "$name.tar.zst" > "$name.tar.zst.sha256" )
{
    echo "# git_sha	$git_sha"
    echo "# qt_version	$qt_version"
    echo "# version	$version"
    echo "# built_utc	$stamp"
    echo "# path	type	mode	sha256"
    while IFS= read -r f; do
        [ -f "$f" ] || continue
        rel=${f#"$root"/}
        mode=$(stat -c %a "$f")
        sha=$(sha256sum "$f" | awk '{print $1}')
        kind=f
        [ -L "$f" ] && kind=l
        printf '%s\t%s\t%s\t%s\n' "$rel" "$kind" "$mode" "$sha"
    done <<EOF
$(cd "$root" && find $paths \( -type f -o -type l \) | sed "s|^|$root/|")
EOF
} > "$out/manifest.tsv"

echo "build-native-bundle: packed $archive ($(du -h "$archive" | awk '{print $1}')), checksum and manifest in $out"