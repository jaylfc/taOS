#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# The snippet set must contain the session environment line (D-Bus activation environment), and the installer must ship it.
# Usage: check-session-env.sh <native dir>
n=$1
f=$n/shell/window/sway/05-session-env.conf
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }
grep -q '^exec dbus-update-activation-environment --systemd WAYLAND_DISPLAY SWAYSOCK XDG_CURRENT_DESKTOP=sway XDG_SESSION_TYPE=wayland$' "$f" \
    && ok "05-session-env.conf has the activation environment line" || bad "05-session-env.conf lacks the exact exec line"
grep -q '^exec_always' "$f" && bad "must be exec, not exec_always" || ok "exec, not exec_always"
# the KWin installer does not ship sway snippets: the sway session environment line is frozen with the sway files
! grep -q '05-session-env' "$n/install-desktop.sh" \
    && ok "install-desktop.sh no longer ships the sway snippet" || bad "install-desktop.sh still ships 05-session-env.conf"
exit $fail
