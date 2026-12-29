#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# check-static.sh [--tree DIR] [--root DIR] [--installer FILE] [--distribution-deps FILE]
#
# The static check of the KWin session component, run by native/install-desktop.sh before it installs
# anything (it replaces the old validation of the compositor config). Reads, never writes.
#   - every file layout.tsv names is in the tree;
#   - every KDE defaults file (profiles/*/) parses: keys sit inside a [group], no group repeats a key;
#   - the key table (kglobalshortcutsrc) has no duplicate keys (the same check, named for what it guards);
#   - every grant (a desktop file asking KWin for a restricted interface) runs a program that either
#     exists under --root (default /) or is declared in the distribution dependency list (a program the
#     distribution provides and the bundle does not ship, e.g. Spectacle), or is one the installer puts
#     into /opt/taos/shell/bin (its pieces and inner_pieces): a grant to a program that is none of these grants nothing;
#   - every shell component the profile starts is a piece the installer installs or a program the
#     component installs itself.
# --tree DIR       the native/kwin tree to check (default: the one this script is in)
# --root DIR       the system root the grants' programs must exist in (default /)
# --installer FILE install-desktop.sh, for the list of shell pieces (default: ../install-desktop.sh of the tree)
# --distribution-deps FILE  the declared distribution programs (default: <tree>/grants/distribution-deps.list)
set -u
here=$(cd "$(dirname "$0")" && pwd)
tree=$here
root=/
installer=
dist_deps=
while [ $# -gt 0 ]; do
    case $1 in
        --tree) tree=${2:?}; shift 2 ;;
        --root) root=${2:?}; shift 2 ;;
        --installer) installer=${2:?}; shift 2 ;;
        --distribution-deps) dist_deps=${2:?}; shift 2 ;;
        *) echo "usage: check-static.sh [--tree DIR] [--root DIR] [--installer FILE] [--distribution-deps FILE]" >&2; exit 2 ;;
    esac
done
[ -n "$installer" ] || installer=$tree/../install-desktop.sh
[ -n "$dist_deps" ] || dist_deps=$tree/grants/distribution-deps.list
root=${root%/}
bad=0
fail() { echo "check-static: $*" >&2; bad=1; }
tab=$(printf '\t')

# 1. the layout and the files it names
[ -r "$tree/layout.tsv" ] || { echo "check-static: $tree/layout.tsv not found" >&2; exit 1; }
while IFS="$tab" read -r kind mode src dst; do
    case $kind in ''|'#'*) continue ;; esac
    [ "$kind" != f ] || [ -f "$tree/$src" ] || fail "layout names $src, which is not in the tree"
done <"$tree/layout.tsv"

# 2. KDE defaults parse; no group repeats a key
for f in "$tree"/profiles/*/*; do
    [ -f "$f" ] || continue
    case ${f##*/} in shell.env) continue ;; esac
    awk -v f="$f" '
        /^[[:space:]]*(#|$)/ { next }
        /^\[.*\][[:space:]]*$/ { g = $0; next }
        /=/ {
            if (g == "") { printf "check-static: %s line %d: key outside any [group]\n", f, NR > "/dev/stderr"; bad = 1; next }
            k = $0; sub(/=.*/, "", k); sub(/[[:space:]]+$/, "", k)
            id = g SUBSEP k
            if (id in seen) { printf "check-static: %s line %d: duplicate key %s in %s\n", f, NR, k, g > "/dev/stderr"; bad = 1 }
            seen[id] = 1
            next
        }
        { printf "check-static: %s line %d: not a group or a key\n", f, NR > "/dev/stderr"; bad = 1 }
        END { exit bad }
    ' "$f" || bad=1
done

# 3. grants: the program each Exec names exists in the root, the distribution provides it, or the installer does
is_declared_dep() { # PATH: true when PATH is in the declared distribution dependency list
    [ -f "$dist_deps" ] || return 1
    grep -qxF "$1" "$dist_deps"
}
is_installed_piece() { # PATH: true when the installer itself puts PATH there
    case $1 in /opt/taos/shell/bin/*) ;; *) return 1 ;; esac
    grep -qE "^(pieces|inner_pieces)=\"([^\"]* )?${1##*/}( [^\"]*)?\"" "$installer" 2>/dev/null
}
for f in $(grep -rlE '^X-KDE-(Wayland-Interfaces|DBUS-Restricted-Interfaces)=' "$tree" --include='*.desktop' 2>/dev/null); do
    for exe in $(sed -n 's/^Exec=\([^ ]*\).*/\1/p' "$f" | sort -u); do
        case $exe in
            /*) [ -x "$root$exe" ] || is_declared_dep "$exe" || is_installed_piece "$exe" || fail "${f#"$tree"/}: the granted program $exe does not exist in ${root:-/} and is not a declared distribution dependency" ;;
            *) fail "${f#"$tree"/}: Exec $exe is not an absolute path" ;;
        esac
    done
done

# 4. the shell components the profile starts are installed by something
for env_file in "$tree"/profiles/*/shell.env; do
    [ -r "$env_file" ] || continue
    comps=$(sed -n 's/^TAOS_SHELL_COMPONENTS="\(.*\)"/\1/p' "$env_file" | tail -n 1)
    for c in $comps; do
        known=0
        grep -q "[ /]bin/$c\$\|[ /]bin/$c[[:space:]]" "$tree/layout.tsv" && known=1
        grep -q "^\(pieces\|optional_pieces\)=\".*\b$c\b" "$installer" 2>/dev/null && known=1
        [ "$c" = taos-window-session-hook ] && known=1
        [ "$known" -eq 1 ] || fail "${env_file#"$tree"/} starts $c, which nothing installs"
    done
done

[ "$bad" -eq 0 ] && echo "check-static: ok"
exit "$bad"
