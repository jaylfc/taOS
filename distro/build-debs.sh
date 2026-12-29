#!/bin/sh
# Build every package under distro/packages/ into distro/dist/.
#
#   build-debs.sh [--out DIR] [--only PACKAGE]...
#
# A package is built from a copy of its tree, so the repository tree is never changed. A package that
# carries files from elsewhere in the repository (one source for every file) has an executable
# stage.sh beside DEBIAN/: it is run with the copy's path as its only argument, from the repository
# root, and is not part of the package.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
out="$here/dist"
only=""
while [ $# -gt 0 ]; do
    case $1 in
        --out) out=${2:?--out needs a directory}; shift 2 ;;
        --only) only="$only ${2:?--only needs a package name}"; shift 2 ;;
        *) echo "usage: build-debs.sh [--out DIR] [--only PACKAGE]..." >&2; exit 2 ;;
    esac
done
mkdir -p "$out"
out=$(cd "$out" && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/taos-debs.XXXXXX")
trap 'rm -rf "$work"' EXIT
matched=0
[ -n "$only" ] || rm -f "$out"/*.deb
for pkg in "$here"/packages/*/; do
    name=$(sed -n 's/^Package: //p' "$pkg/DEBIAN/control")
    if [ -n "$only" ]; then
        case " $only " in *" $name "*) ;; *) continue ;; esac
    fi
    matched=1
    # with --only, only this package's own older debs go; other packages' debs stay
    [ -z "$only" ] || rm -f "$out/${name}"_*.deb
    ver=$(sed -n 's/^Version: //p' "$pkg/DEBIAN/control")
    arch=$(sed -n 's/^Architecture: //p' "$pkg/DEBIAN/control")
    stage="$work/$name"
    mkdir -p "$stage"
    cp -a "$pkg". "$stage"/
    # CI gives each build its own, newer version (TAOS_DEB_VERSION_SUFFIX=+r<run>), so an update installs it
    ver=$ver${TAOS_DEB_VERSION_SUFFIX:-}
    sed -i "s/^Version: .*/Version: $ver/" "$stage/DEBIAN/control"
    if [ -x "$stage/stage.sh" ]; then
        (cd "$repo" && "$stage/stage.sh" "$stage")
        rm -f "$stage/stage.sh"
    fi
    dpkg-deb --root-owner-group --build "$stage" "$out/${name}_${ver}_${arch}.deb" >/dev/null
    echo "$out/${name}_${ver}_${arch}.deb"
done
if [ -n "$only" ] && [ "$matched" -eq 0 ]; then
    echo "build-debs.sh: --only matched no package:$only" >&2
    exit 1
fi
