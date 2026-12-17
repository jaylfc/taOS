#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Regression test for tsk-apzyiv: taos-kwin-session inner must gracefully close
# open desktop windows (via taos-window close) before stopping the shell/KWin so
# Chromium site apps flush cookies and write exit_type=Normal on session logout.
set -u
. "$(dirname "$0")/lib.sh"

logout_closes_windows_before_shell_stop() {
    local d bin state log pid rc
    d=$(scratch)
    bin="$d/bin"
    state="$d/run"
    log="$d/events.log"
    mkdir -p "$bin" "$state" "$d/prefix/bin"
    chmod 700 "$state"

    cat >"$d/prefix/bin/taos-kwin-display" <<'SH'
#!/bin/sh
exit 0
SH
    chmod 755 "$d/prefix/bin/taos-kwin-display"

    # Fake taos-window: lists two open windows until both are closed via "close <id>".
    cat >"$bin/taos-window" <<SH
#!/bin/sh
cmd=\${1:-}
case "\$cmd" in
list)
    if [ -f "$d/closed-101" ] && [ -f "$d/closed-202" ]; then
        printf '[]\n'
    elif [ -f "$d/closed-101" ]; then
        printf '[{"id": 202, "app_id": "chrome-www.youtube.com__-Default"}]\n'
    else
        printf '[{"id": 101, "app_id": "taos-messages"}, {"id": 202, "app_id": "chrome-www.youtube.com__-Default"}]\n'
    fi ;;
close)
    printf 'close:%s\n' "\$2" >>"$log"
    : >"$d/closed-\$2" ;;
esac
SH
    chmod 755 "$bin/taos-window"

    cat >"$bin/taos-shell-session" <<SH
#!/bin/sh
printf 'shell:%s\n' "\$1" >>"$log"
SH
    chmod 755 "$bin/taos-shell-session"

    PATH="$bin:$PATH" XDG_RUNTIME_DIR="$state" TAOS_KWIN_PREFIX="$d/prefix" TAOS_KWIN_TEST=1 \
        sh "$KWIN_DIR/session/taos-kwin-session" inner >/dev/null 2>&1 &
    pid=$!

    local i=0
    while [ "$i" -lt 40 ] && ! grep -q '^shell:start$' "$log" 2>/dev/null; do
        sleep 0.05
        i=$((i + 1))
    done

    kill -TERM "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null
    rc=$?

    local order
    order=$(tr '\n' ',' <"$log" 2>/dev/null || true)
    rm -rf "$d"

    [ "$rc" -eq 0 ] \
        && printf '%s' "$order" | grep -q 'close:101,' \
        && printf '%s' "$order" | grep -q 'close:202,' \
        && printf '%s' "$order" | grep -q 'close:202,shell:stop,'
}

check "logout closes open windows before stopping the shell" logout_closes_windows_before_shell_stop
finish
