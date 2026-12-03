#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# shell-env-rewrite.sh <in> <out>: carry /etc/taos/shell.env over to the installed runtime.
#
# The file is read by the session and by every app wrapper, so it is parsed, not guessed at. Only a small, fixed grammar is
# understood (one statement per line):
#     blank | # comment | [export] NAME=value [NAME=value]... | export NAME... | unset NAME... | . /absolute/path | source /absolute/path
# with a value that is unquoted, 'single quoted' or "double quoted" and holds no command substitution. ANYTHING ELSE is
# refused (exit 1, the lines named) and nothing is written: quoted or $HOME/~ sourcing, conditional sourcing (&&, ||, if,
# [ ... ]), several statements on a line, nested sourcing, a variable it does not know how to carry.
#
# A line that sources a file under /home (the interim Qt of the build machine) is replaced by the runtime in /opt/taos/qt;
# the GPU session variables that file set are kept. LD_LIBRARY_PATH is searched BEFORE every RUNPATH, so no file may set it.
set -u
# the prefix whose files are replaced (a person\'s home); the tests give their own
HOMEPFX=${TAOS_SHELL_ENV_HOME_PREFIX:-/home/}
in=${1:?input}; out=${2:?output}
[ -r "$in" ] || { echo "shell-env-rewrite: cannot read $in" >&2; exit 1; }
tmp=$(mktemp "${TMPDIR:-/tmp}/taos-shell-env.XXXXXX") || exit 1
trap 'rm -f "$tmp" "$tmp.src"' EXIT

# parse <mode> <file>: mode main or sourced. Prints "REPLACE <path>" for a /home source, "KEEP <path>" for another
# source, "SET <name> <value>" for each assignment, and "BAD <line number>: <why>" for what it does not understand.
parse() {
    awk -v MODE="$1" -v HOMEPFX="$HOMEPFX" '
    function trim(s) { sub(/^[ \t]+/, "", s); sub(/[ \t]+$/, "", s); return s }
    BEGIN {
        NAME = "[A-Za-z_][A-Za-z_0-9]*"
        VAR  = "(\\$" NAME "|\\$\\{" NAME "\\})"
        UNQ  = "([A-Za-z0-9_@%+=:,./-]|" VAR ")+"
        SQ   = "\047[^\047]*\047"
        DQ   = "\"([^\"$`\\\\]|" VAR ")*\""
        VAL  = "(" SQ "|" DQ "|" UNQ ")?"
        ABS  = "(/[A-Za-z0-9_@%+=:,./-]+|\"/[A-Za-z0-9_@%+=:,./-]+\"|\047/[A-Za-z0-9_@%+=:,./-]+\047)"
    }
    {
        line = trim($0)
        if (line == "" || line ~ /^#/) next
        # a trailing comment after whitespace is a comment only when the rest has no quote that could hide the #
        if (line ~ /[ \t]#/ && line !~ /["\047]/) sub(/[ \t]+#.*$/, "", line)
        rest = line
        if (match(rest, /^(\.|source)[ \t]+/)) {
            p = trim(substr(rest, RLENGTH + 1))
            if (p ~ ("^" ABS "$")) {
                gsub(/^["\047]|["\047]$/, "", p)
                if (MODE == "sourced") { print "BAD " NR ": nested sourcing (" p ")"; next }
                print ((index(p, HOMEPFX) == 1) ? "REPLACE " : "KEEP ") p
                next
            }
            print "BAD " NR ": a source line that is not one plain absolute path: " line; next
        }
        if (match(rest, /^unset[ \t]+/)) {
            rest = substr(rest, RLENGTH + 1); ok = 1
            while (rest != "") { sub(/^[ \t]+/, "", rest); if (match(rest, "^" NAME "([ \t]+|$)")) { n = substr(rest, 1, RLENGTH); sub(/[ \t]+$/, "", n); print "UNSET " n; rest = substr(rest, RLENGTH + 1) } else { ok = 0; break } }
            if (!ok) print "BAD " NR ": " line
            next
        }
        isexp = 0
        if (match(rest, /^export[ \t]+/)) { isexp = 1; rest = substr(rest, RLENGTH + 1) }
        # export NAME NAME (no value)
        if (isexp && rest ~ ("^" NAME "([ \t]+" NAME ")*[ \t]*$")) next
        ok = 1
        while (rest != "") {
            sub(/^[ \t]+/, "", rest)
            if (rest == "") break
            if (match(rest, "^" NAME "=" VAL)) {
                tok = substr(rest, 1, RLENGTH); after = substr(rest, RLENGTH + 1)
                if (after != "" && after !~ /^[ \t]/) { ok = 0; break }
                nm = tok; sub(/=.*$/, "", nm); val = tok; sub(/^[^=]*=/, "", val)
                print "SET " nm " " val
                rest = after
            } else { ok = 0; break }
        }
        if (!ok || line == "") print "BAD " NR ": " line
    }' "$2"
}

fail=0
bad() { echo "shell-env-rewrite: $1" >&2; fail=1; }

parse main "$in" >"$tmp" || { echo "shell-env-rewrite: the parser failed on $in; nothing was written" >&2; exit 1; }
grep '^BAD ' "$tmp" | while IFS= read -r l; do echo "shell-env-rewrite: $in line ${l#BAD }" >&2; done
if grep -q '^BAD ' "$tmp"; then echo "shell-env-rewrite: nothing understood past that point can be carried over safely; fix the lines and run again" >&2; exit 1; fi
if grep -E '^SET LD_LIBRARY_PATH ' "$tmp" >/dev/null; then bad "$in sets LD_LIBRARY_PATH, which is searched before every RUNPATH"; fi
for src in $(sed -n 's/^KEEP //p' "$tmp"); do
    [ -r "$src" ] || continue
    if sed -e 's/#.*//' "$src" | grep -q 'LD_LIBRARY_PATH'; then bad "$src (sourced by $in) mentions LD_LIBRARY_PATH"; fi
done
replace=$(sed -n 's/^REPLACE //p' "$tmp")
carry=""
for src in $replace; do
    [ -r "$src" ] || { bad "$in sources $src, which cannot be read here, so its variables cannot be carried over"; continue; }
    parse sourced "$src" >"$tmp.src" || { bad "the parser failed on $src"; continue; }
    if grep -q '^BAD ' "$tmp.src"; then sed -n 's/^BAD /  /p' "$tmp.src" | while IFS= read -r l; do echo "shell-env-rewrite: $src line$l" >&2; done; fail=1; continue; fi
    unknown=$(sed -n 's/^SET \([^ ]*\) .*/\1/p; s/^UNSET \(.*\)/\1/p' "$tmp.src" | sort -u | grep -v -x -E 'Q|P|LD_LIBRARY_PATH|QT_PLUGIN_PATH|QML_IMPORT_PATH|QML2_IMPORT_PATH|__EGL_VENDOR_LIBRARY_FILENAMES|MESA_LOADER_DRIVER_OVERRIDE|LIBVA_DRIVER_NAME' | tr '\n' ' ')
    [ -z "$unknown" ] || { bad "$src sets variables that cannot be carried over: $unknown"; continue; }
    for gv in __EGL_VENDOR_LIBRARY_FILENAMES MESA_LOADER_DRIVER_OVERRIDE LIBVA_DRIVER_NAME; do
        v=$(sed -n "s/^SET $gv //p" "$tmp.src" | tail -n 1)
        [ -n "$v" ] || continue
        case $v in *'$'*) bad "$src: $gv refers to another variable; write its value out"; continue ;; esac
        carry="$carry
export $gv=$v"
    done
done
[ "$fail" -eq 0 ] || exit 1

# build the output: the sourcing lines of /home are replaced by the runtime block, everything else is kept as it was
block="# taOS runtime: Qt, LayerShellQt and the taOS libraries are installed under /opt/taos (binaries find them by RUNPATH).
QT_PLUGIN_PATH=/opt/taos/qt/plugins
QML_IMPORT_PATH=/opt/taos/qt/qml
export QT_PLUGIN_PATH QML_IMPORT_PATH
unset LD_LIBRARY_PATH$carry"
awk -v block="$block" -v HOMEPFX="$HOMEPFX" '
    { l = $0; sub(/^[ \t]*(\.|source)[ \t]+["\047]?/, "", l) }
    $0 ~ /^[ \t]*(\.|source)[ \t]+/ && index(l, HOMEPFX) == 1 { print block; next }
    { print }' "$in" >"$out"
