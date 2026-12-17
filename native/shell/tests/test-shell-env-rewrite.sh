#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# native/shell-env-rewrite.sh: every form of shell.env it understands is carried over correctly and every form it does
# not understand is REFUSED (never silently dropped). Usage: test-shell-env-rewrite.sh <native/shell-env-rewrite.sh>
set -u
TOOL=${1:?path to shell-env-rewrite.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/taos-shenv-test.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }
mkdir -p "$T/home/jay"
# the tool decides on the literal prefix /home/, so the sourced file is addressed through a path that starts with it only in the text
good_env() { cat >"$T/env.sh" <<'EOS'
Q=/opt/q
P=/opt/p
export LD_LIBRARY_PATH=$Q/lib:$P/lib
export QT_PLUGIN_PATH=$P/plugins:$Q/plugins
export QML_IMPORT_PATH=$P/qml
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
export MESA_LOADER_DRIVER_OVERRIDE=iris
export LIBVA_DRIVER_NAME=none
EOS
}
run() { # name, expect (ok|refuse), shell.env text
    printf '%s\n' "$3" >"$T/in"; rm -f "$T/out"
    if sh "$TOOL" "$T/in" "$T/out" 2>"$T/err"; then r=ok; else r=refuse; fi
    if [ "$r" = "$2" ]; then ok "$1"; else bad "$1 (expected $2, got $r: $(head -c 200 "$T/err"))"; fi
}
# the tool replaces what is sourced from under a prefix (/home/ in production); the test uses its own directory as the prefix
export TAOS_SHELL_ENV_HOME_PREFIX="$T/home/"
HOMEFILE=$T/home/jay/env.sh
good_env
cp "$T/env.sh" "$HOMEFILE"
run "plain /home source is replaced" ok ". $HOMEFILE
TAOS_SHELL_BIN_DIR=/opt/taos/shell/bin
export TAOS_SHELL_BIN_DIR"
grep -q 'QT_PLUGIN_PATH=/opt/taos/qt/plugins' "$T/out" && grep -q 'export MESA_LOADER_DRIVER_OVERRIDE=iris' "$T/out" && ! grep -q "$T/home" "$T/out" && grep -q 'unset LD_LIBRARY_PATH' "$T/out" && grep -q 'TAOS_SHELL_BIN_DIR=/opt/taos/shell/bin' "$T/out" \
    && ok "the runtime block and the GPU variables are written, the sourcing line is gone, the rest is kept" || { bad "output wrong"; cat "$T/out"; }
run "quoted source is replaced too" ok ". \"$HOMEFILE\""
grep -q "$T/home" "$T/out" && bad "quoted source left in the output" || ok "the quoted source line is gone"
run "source (bash spelling)" ok "source $HOMEFILE"
printf 'A=1\n. %s/nested.sh\n' "$T/home/jay" >"$T/home/jay/nested.sh"
run "nested sourcing is refused" refuse ". $T/home/jay/nested.sh"
printf 'Q=/x\nSECRET_TOKEN=abc\n' >"$T/home/jay/unknown.sh"
run "an unknown variable in the sourced file is refused" refuse ". $T/home/jay/unknown.sh"
run "an unreadable source is refused" refuse ". $T/home/jay/missing.sh"
printf 'export LD_LIBRARY_PATH=/x\nexport MESA_LOADER_DRIVER_OVERRIDE=$Q/x\n' >"$T/home/jay/gpuvar.sh"
run "a GPU variable that refers to another variable is refused" refuse ". $T/home/jay/gpuvar.sh"
run "assignments and exports" ok 'A=1
export A
export B=2 C="three"
unset D'
run "export on its own line" ok 'QT_PLUGIN_PATH=/x
export QT_PLUGIN_PATH'
run "comments and blanks" ok '# a comment

A=1   # trailing'
run "\$HOME sourcing is refused" refuse '. $HOME/env.sh'
run "tilde sourcing is refused" refuse '. ~/env.sh'
run "quoted \$HOME sourcing is refused" refuse '. "$HOME/env.sh"'
run "conditional sourcing is refused" refuse '[ -r /home/x/env.sh ] && . /home/x/env.sh'
run "if/fi is refused" refuse 'if [ -r /x ]; then
. /x
fi'
run "two statements on a line are refused" refuse 'A=1; B=2'
run "command substitution is refused" refuse 'A=$(hostname)'
run "backticks are refused" refuse 'A=`hostname`'
run "a plain command is refused" refuse 'xrdb -merge ~/.Xresources'
run "LD_LIBRARY_PATH in the file is refused" refuse 'export LD_LIBRARY_PATH=/x/lib'
run "LD_LIBRARY_PATH assigned alone is refused" refuse 'LD_LIBRARY_PATH=/x/lib'
run "unset LD_LIBRARY_PATH is fine" ok 'unset LD_LIBRARY_PATH'
printf 'export LD_LIBRARY_PATH=/y\n' >"$T/other.sh"
run "a non-home source that sets LD_LIBRARY_PATH is refused" refuse ". $T/other.sh"
printf 'A=1\n' >"$T/fine.sh"
run "a non-home source is kept as it is" ok ". $T/fine.sh"
exit $fail
