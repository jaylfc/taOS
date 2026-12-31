#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# The phone profile of taos-kwin-session (tsk-vnrlsx), end to end with stub programs: KWin, the guard's unit and the
# shell are fakes that write down what they were asked to do. What must hold on a phone:
#   - the session starts locked, and nothing of it is written to ~/.config;
#   - without a running taos-screen-guard there is no session (an OLED panel must not stay lit), and a guard that
#     cannot get the panel off, stands still or keeps restarting counts as none; neither may KWin hang;
#   - only an end somebody asked for is a clean exit: every other end is a failure, so systemd's OnFailure=
#     brings the previous shell back.
# The desktop profile is run through the same stubs, so a phone rule that leaks into it is caught here.
set -u
. "$(dirname "$0")/lib.sh"

# setup: a scratch root in $D with every program the session calls replaced by a stub that logs to $D/events.log.
setup() {
    D=$(scratch)
    mkdir -p "$D/bin" "$D/run" "$D/home" "$D/prefix/bin"
    chmod 700 "$D/run"
    : >"$D/events.log"
    cp "$KWIN_DIR/session/taos-kwin-session" "$KWIN_DIR/session/taos-kwin-session-inner" "$D/prefix/bin/"
    chmod 755 "$D/prefix/bin/"*
    local s
    for s in taos-kwin-display taos-kwin-seed; do stub "$D/prefix/bin/$s" "echo \"$s \$*\" >>'$D/events.log'"; done
    for s in taos-shell-session taos-launcher taos-window; do stub "$D/bin/$s" "echo \"$s \$*\" >>'$D/events.log'"; done
    # what the shell's components (the window bridge among them) inherit: it decides which KWin scripts are loaded
    stub "$D/bin/taos-shell-session" "echo \"taos-shell-session \$*\" >>'$D/events.log'
[ \"\$1\" != start ] || echo \"shell-profile \$TAOS_KWIN_PROFILE\" >>'$D/events.log'"
    stub "$D/bin/kbuildsycoca6" 'exit 0'
    stub "$D/bin/taos-appgroups" 'exit 0'
    # The guard is "running" while $D/guard-up exists. Each time it is asked for, it has just written its health file:
    # the word in $D/word, a new counter unless $D/frozen exists, a new pid every N times if $D/restarting holds N.
    : >"$D/guard-up"; echo ok >"$D/word"; echo 0 >"$D/checks"
    stub "$D/bin/systemctl" "case \"\$*\" in
*is-active*)
    [ -e '$D/guard-up' ] || exit 1
    n=\$((\$(cat '$D/checks') + 1)); echo \$n >'$D/checks'
    c=\$n; [ ! -e '$D/frozen' ] || c=7
    p=42; [ ! -e '$D/restarting' ] || p=\$((n / \$(cat '$D/restarting')))
    w=\$(cat '$D/word'); [ ! -e '$D/bad-until' ] || [ \$n -gt \$(cat '$D/bad-until') ] || w=lit
    [ -e '$D/no-health' ] || echo \"\$p \$c \$w\" >'$D/run/taos-screen-guard.health'
    exit 0 ;;
*) echo \"systemctl \$*\" >>'$D/events.log' ;;
esac"
    stub "$D/bin/busctl" "echo \"busctl \$*\" >>'$D/events.log'; [ ! -e '$D/kwin-hung' ]"
    # KWIN_STUB_HANG=1: does not end with the inner program and ignores TERM, as a KWin whose event loop is stuck.
    # KWin: notes its arguments and environment, then runs the inner program and ends with KWIN_STUB_RC when
    # it does, as the real one ends with --exit-with-session. KWIN_STUB_QUIT=1: ends at once.
    stub "$D/bin/kwin_wayland" "echo \"kwin \$*\" >>'$D/events.log'
echo \"rights \$(sed -n 's/^Cap\\(Inh\\|Amb\\):[[:space:]]*//p' /proc/self/status | tr '\\n' ' ')\" >>'$D/events.log'
echo \"config-dirs \$XDG_CONFIG_DIRS\" >>'$D/events.log'
echo \"data-dirs \$XDG_DATA_DIRS\" >>'$D/events.log'
[ -z \"\${KWIN_STUB_QUIT:-}\" ] || exit \"\${KWIN_STUB_RC:-0}\"
while [ \$# -gt 1 ]; do [ \"\$1\" != --exit-with-session ] || inner=\$2; shift; done
if [ -n \"\${KWIN_STUB_HANG:-}\" ]; then
    trap '' TERM
    \"\$inner\" &
    while :; do sleep 0.2; done
fi
\"\$inner\" & p=\$!
trap 'kill \$p 2>/dev/null; wait \$p; exit 0' TERM
wait \$p
echo \"inner-rc \$?\" >>'$D/events.log'
exit \"\${KWIN_STUB_RC:-0}\""
}
stub() { printf '#!/bin/sh\n%s\n' "$2" >"$1"; chmod 755 "$1"; }

# start ARGS...: the real script in the scratch root, in the background. $PID is timeout itself, which passes a TERM
# on to the session and all its children, as systemd does. No session may outlive 20 s here.
start() {
    # A shell cannot trap an INT that was ignored when it started, and bash ignores it for background jobs.
    # shellcheck disable=SC2086
    ${WITH_RIGHT:-} env --default-signal=INT -u TAOS_KWIN_PROFILE KWIN_STUB_QUIT="${KWIN_STUB_QUIT:-}" PATH="$D/bin:$PATH" HOME="$D/home" XDG_RUNTIME_DIR="$D/run" XDG_CONFIG_DIRS=/etc/xdg \
        TAOS_KWIN_PREFIX="$D/prefix" TAOS_KWIN_TEST=1 TAOS_KWIN_GUARD_SETTLE=0.1 TAOS_KWIN_GUARD_CHECK="${CHECK_EVERY:-0.2}" TAOS_KWIN_KILL_AFTER=0.5 \
        timeout -k 2 20 "$D/prefix/bin/taos-kwin-session" "$@" >"$D/out.log" 2>&1 &
    PID=$!
}
session() { start "$@"; wait "$PID"; }
wait_for() { local i=0; while [ "$i" -lt 100 ]; do grep -q -- "$1" "$D/events.log" && return 0; sleep 0.05; i=$((i + 1)); done; echo "never saw: $1"; show; return 1; }
show() { cat "$D/events.log" "$D/out.log"; }
has() { grep -q -- "$1" "$D/events.log" || { echo "missing: $1"; show; return 1; }; }
hasnt() { ! grep -q -- "$1" "$D/events.log" || { echo "unexpected: $1"; show; return 1; }; }
rc_is() { [ "$1" -eq "$2" ] || { echo "exit $1, wanted $2"; show; return 1; }; }
# run_until_shell PROFILE: start in the background and wait until the shell is up. Sets PID.
run_until_shell() { start --profile "$1"; wait_for '^taos-shell-session start'; }
stop_and_wait() { kill -TERM "$PID"; wait "$PID"; }
# The session's helpers may still write a last line into $D; one that goes on for 3 s fails the check.
clean() { local i; for i in $(seq 60); do rm -rf "$D" 2>/dev/null && return 0; sleep 0.05; done; rm -rf "$D"; }

phone_starts_locked_with_its_own_defaults() {
    setup
    run_until_shell mobile || return 1
    stop_and_wait
    has '^kwin .*--lockscreen' && has "^config-dirs $D/prefix/share/profiles/mobile:" \
        && has "^systemctl --user restart taos-screen-guard.service" || return 1
    clean
}
# with_right: sets WITH_RIGHT to what starts a program with CAP_WAKE_ALARM as its child programs inherit it, as systemd's
# login does on the phone. It needs a user namespace or sudo.
with_right() {
    local give="setpriv --inh-caps=+wake_alarm --ambient-caps=+wake_alarm"
    for WITH_RIGHT in "unshare -Ur $give" "sudo -n $give --reuid=$(id -u) --regid=$(id -g) --init-groups" "$give"; do
        $WITH_RIGHT grep -Eq '^CapAmb:[[:space:]]*0*8' /proc/self/status 2>/dev/null && return 0
    done
    echo "cannot give a program a right here (no user namespace, no sudo)"; return 1
}
the_logins_rights_reach_no_program() {
    local WITH_RIGHT
    setup; with_right || return 1
    KWIN_STUB_QUIT=1 session --profile "$1"
    has '^kwin ' && has '^rights 0000000000000000 0000000000000000 $' || return 1
    clean
}
phone_drops_the_logins_rights() { the_logins_rights_reach_no_program mobile; }
desktop_drops_the_logins_rights() { the_logins_rights_reach_no_program desktop; }
rights_that_cannot_be_dropped_do_not_stop_the_session() {
    local WITH_RIGHT
    setup; with_right || return 1
    stub "$D/bin/setpriv" 'exit 1'
    KWIN_STUB_QUIT=1 session --profile mobile
    has '^kwin ' && has '^rights 0*8' || return 1
    grep -q "extra rights stay" "$D/out.log" || { show; return 1; }
    clean
}
phone_leaves_config_and_display_alone() {
    setup
    run_until_shell mobile || return 1
    stop_and_wait
    hasnt '^taos-kwin-seed' && hasnt '^taos-kwin-display' || return 1
    [ -z "$(find "$D/home" -type f)" ] || { echo "wrote into HOME: $(find "$D/home" -type f)"; return 1; }
    clean
}
guard_runs_before_the_shell() {
    setup
    run_until_shell mobile || return 1
    stop_and_wait
    local g s
    g=$(grep -n '^systemctl --user restart taos-screen-guard.service' "$D/events.log" | head -n 1 | cut -d: -f1)
    s=$(grep -n '^taos-shell-session start' "$D/events.log" | head -n 1 | cut -d: -f1)
    [ -n "$g" ] && [ "$g" -lt "$s" ] || { show; return 1; }
    clean
}
no_guard_means_no_session() {
    setup; rm "$D/guard-up"
    session --profile mobile; rc_is $? 1 && hasnt '^taos-shell-session start' && has '^inner-rc 1' || return 1
    clean
}
guard_lost_later_ends_the_session() {
    setup
    run_until_shell mobile || return 1
    rm "$D/guard-up"
    wait "$PID"; rc_is $? 1 && has '^inner-rc 1' && has '^taos-shell-session stop' || return 1
    clean
}
checks_past() { local i=0; while [ "$i" -lt 200 ]; do [ "$(cat "$D/checks" 2>/dev/null || echo 0)" -gt "$1" ] 2>/dev/null && return 0; sleep 0.05; i=$((i + 1)); done; echo "never got past $1 checks"; show; return 1; }
healthy_guard_keeps_the_session() {
    setup
    run_until_shell mobile || return 1
    checks_past 12 || return 1
    kill -0 "$PID" || { echo "the session ended"; show; return 1; }
    stop_and_wait; rc_is $? 0 && has '^busctl --user call org.freedesktop.ScreenSaver .* GetActive' || return 1
    clean
}
two_bad_checks_are_forgiven() {
    setup; echo 3 >"$D/bad-until"  # the start itself asks once, so the loop sees two of them
    run_until_shell mobile || return 1
    checks_past 12 || return 1
    kill -0 "$PID" || { echo "the session ended"; show; return 1; }
    grep -q 'says: lit (2 of 3)' "$D/out.log" || { echo "the bad checks never happened"; show; return 1; }
    stop_and_wait; rc_is $? 0 || return 1
    clean
}
# ends_after WORDS SETUP...: with the session up, SETUP is run; the session must end as a failure and say WORDS.
ends_after() {
    local words=$1; shift
    setup
    run_until_shell mobile || return 1
    checks_past 3 || return 1
    "$@"
    wait "$PID"; rc_is $? 1 && has '^inner-rc 1' && has '^taos-shell-session stop' || return 1
    grep -q "$words" "$D/out.log" || { echo "not said: $words"; show; return 1; }
    clean
}
panel_that_stays_lit_ends_the_session() { ends_after 'says: lit (3 of 3)' eval 'echo lit >"$D/word"'; }
panel_nobody_can_read_ends_the_session() { ends_after 'says: blind (3 of 3)' eval 'echo blind >"$D/word"'; }
guard_that_stands_still_ends_the_session() { ends_after 'stands still (3 of 3)' eval ': >"$D/frozen"'; }
guard_without_health_ends_the_session() { ends_after 'reports nothing (3 of 3)' eval ': >"$D/no-health"; rm -f "$D/run/taos-screen-guard.health"'; }
guard_that_keeps_restarting_ends_the_session() { ends_after 'keeps restarting' eval 'echo 1 >"$D/restarting"'; }
# Six restarts, but never more than two within the time that counts (1 s here, an hour on the phone).
old_guard_restarts_are_forgotten() {
    setup; echo 4 >"$D/restarting"
    TAOS_KWIN_GUARD_WINDOW=1 run_until_shell mobile || return 1
    checks_past 25 || return 1
    kill -0 "$PID" || { echo "the session ended"; show; return 1; }
    stop_and_wait; rc_is $? 0 || return 1
    clean
}
kwin_that_does_not_answer_ends_the_session() { ends_after 'KWin does not answer (3 of 3)' eval ': >"$D/kwin-hung"'; }
gone() { ! kill -0 "$1" 2>/dev/null || { echo "KWin $1 is still running"; show; return 1; }; }
hung_kwin_is_killed() {
    setup
    KWIN_STUB_HANG=1 run_until_shell mobile || return 1
    local k; k=$(cat "$D/run/taos-kwin/kwin.pid")
    : >"$D/kwin-hung"
    wait "$PID"; rc_is $? 137 && gone "$k" || return 1
    clean
}
asked_stop_kills_a_hung_kwin() {
    setup
    KWIN_STUB_HANG=1 run_until_shell mobile || return 1
    local k; k=$(cat "$D/run/taos-kwin/kwin.pid")
    stop_and_wait; rc_is $? 0 && gone "$k" || return 1
    clean
}
# KWin dies and a second session starts while the first one's watcher is still there: it must leave, and touch neither the
# second KWin nor the shell.
old_watcher_leaves_a_second_session_alone() {
    setup
    run_until_shell mobile || return 1
    local inner second i=0
    inner=$(cat "$D/run/taos-kwin/inner.pid")
    mkdir "$D/second"; stub "$D/second/kwin_wayland" 'while :; do sleep 0.2; done'
    "$D/second/kwin_wayland" & second=$!
    kill -9 "$(cat "$D/run/taos-kwin/kwin.pid")"
    wait "$PID"
    echo "$second" >"$D/run/taos-kwin/kwin.pid"
    rm "$D/guard-up"
    while kill -0 "$inner" 2>/dev/null && [ "$i" -lt 200 ]; do sleep 0.05; i=$((i + 1)); done
    ! kill -0 "$inner" 2>/dev/null || { echo "the old watcher is still there"; show; kill "$inner" "$second"; return 1; }
    sleep 1.5   # past both kill steps
    kill "$second" 2>/dev/null || { echo "the second KWin was killed"; show; return 1; }
    [ "$(grep -c '^taos-shell-session stop' "$D/events.log")" -eq 1 ] || { echo "the shell was stopped twice"; show; return 1; }
    clean
}
# The same watcher, told to stop (a hangup of the terminal reaches it too) before it has looked again.
old_watcher_told_to_stop_leaves_the_second_shell_alone() {
    setup
    CHECK_EVERY=15 run_until_shell mobile || return 1
    local inner i=0
    inner=$(cat "$D/run/taos-kwin/inner.pid")
    sleep 0.5   # into the first wait of the watch loop
    kill -9 "$(cat "$D/run/taos-kwin/kwin.pid")"
    wait "$PID"
    kill -HUP "$inner" || { echo "the old watcher was gone already"; show; return 1; }
    while kill -0 "$inner" 2>/dev/null && [ "$i" -lt 100 ]; do sleep 0.05; i=$((i + 1)); done
    ! kill -0 "$inner" 2>/dev/null || { echo "the old watcher is still there"; show; kill -9 "$inner"; return 1; }
    [ "$(grep -c '^taos-shell-session stop' "$D/events.log")" -eq 1 ] \
        && [ "$(grep -c '^systemctl --user stop taos-screen-guard' "$D/events.log")" -eq 1 ] || { echo "stopped twice"; show; return 1; }
    clean
}
asked_stop_is_a_clean_end() {
    setup
    run_until_shell mobile || return 1
    stop_and_wait; rc_is $? 0 && has '^taos-shell-session stop' && has '^systemctl --user stop taos-screen-guard.service' || return 1
    clean
}
# The terminal was hung up (or an interrupt came): nobody chose another shell, so the previous one must come back.
# systemd itself takes a death by HUP or INT for a clean end, so the exit code has to say it.
hangup_brings_the_previous_shell_back() {
    local s
    for s in HUP INT; do
        setup
        run_until_shell mobile || return 1
        kill -"$s" "$PID"; wait "$PID"; rc_is $? 1 && has '^taos-shell-session stop' && has '^systemctl --user stop taos-screen-guard.service' \
            || { echo "signal: $s"; return 1; }
        clean
    done
}
hangup_before_kwin_brings_the_previous_shell_back() {
    local s
    for s in HUP INT; do
        setup; stub "$D/bin/kbuildsycoca6" "echo sycoca >>'$D/events.log'; sleep 1"
        start --profile mobile; wait_for '^sycoca' || return 1
        kill -"$s" "$PID"; wait "$PID"; rc_is $? 1 && hasnt '^kwin' || { echo "signal: $s"; return 1; }
        clean
    done
}
# A shutdown sends TERM to the unit and TERM plus HUP to the login's scope. A shell runs the traps of signals that wait
# together by number, HUP first: the stop must still win, or the kiosk starts while the phone goes down.
stop_with_a_hangup_is_a_clean_end() {
    setup
    run_until_shell mobile || return 1
    local outer
    outer=$(awk '/^PPid:/ { print $2 }' "/proc/$(cat "$D/run/taos-kwin/kwin.pid")/status")
    kill -STOP "$outer"; kill -TERM "$outer"; kill -HUP "$outer"; kill -CONT "$outer"
    wait "$PID"; rc_is $? 0 && has '^taos-shell-session stop' || return 1
    clean
}
# Log out in the launcher's power menu ends the phone session; the previous shell must come back, so it counts as a failure.
logout_brings_the_previous_shell_back() {
    setup
    run_until_shell mobile || return 1
    PATH="$D/bin:$PATH" XDG_RUNTIME_DIR="$D/run" TAOS_KWIN_TEST=1 "$D/prefix/bin/taos-kwin-session" logout || return 1
    wait "$PID"; rc_is $? 1 && has '^inner-rc 0' && has '^taos-shell-session stop' || return 1
    clean
}
phone_end_nobody_asked_for_is_a_failure() {
    setup
    KWIN_STUB_QUIT=1 KWIN_STUB_RC=0 session --profile mobile; rc_is $? 1 || return 1
    clean
}
phone_keeps_kwins_own_error_code() {
    setup
    KWIN_STUB_QUIT=1 KWIN_STUB_RC=7 session --profile mobile; rc_is $? 7 || return 1
    clean
}
unknown_profile_is_refused() {
    setup
    session --profile tablet; rc_is $? 2 && hasnt '^kwin' || return 1
    session --profile; rc_is $? 2 && hasnt '^kwin' || return 1
    clean
}
# What the phone profile hands the shell supervisor: the launcher must run as the home screen, not as the pop-over.
launcher_is_the_home_screen() {
    ( . "$KWIN_DIR/profiles/mobile/shell.env"
      case " $TAOS_SHELL_COMPONENTS " in *" taos-launcher "*) ;; *) echo "no launcher: $TAOS_SHELL_COMPONENTS"; exit 1 ;; esac
      [ "$TAOS_SHELL_ARGS_TAOS_LAUNCHER" = --home ] || { echo "launcher args: $TAOS_SHELL_ARGS_TAOS_LAUNCHER"; exit 1; } )
}
# The phone's shared sign-in client may sit in the same folder as taos-shell-session, with an older program of the
# same name first on PATH. The real supervisor must start the one in the folder, with `sso --wait`, and never the other.
phone_starts_the_shared_sign_in_from_its_own_folder() {
    setup
    mkdir -p "$D/script"
    cp "$KWIN_DIR/../shell/taos-shell-session" "$D/script/taos-shell-session"
    chmod 755 "$D/script/taos-shell-session"
    stub "$D/script/taos-session" 'echo "RIGHT taos-session $*" >>"'$D'/events.log"'
    rm "$D/guard-up"   # the stub's systemctl says "active" to every question, also to "does another service sign in?"
    stub "$D/bin/taos-session" 'echo "WRONG taos-session $*" >>"'$D'/events.log"'
    PATH="$D/bin:$PATH" XDG_RUNTIME_DIR="$D/run" TAOS_SHELL_ENV_FILE="$KWIN_DIR/profiles/mobile/shell.env" \
        "$D/script/taos-shell-session" start >"$D/out.log" 2>&1
    wait_for '^RIGHT taos-session sso --wait' || return 1
    ! grep -q '^WRONG' "$D/events.log" || { echo "the wrong client was started"; show; return 1; }
    PATH="$D/bin:$PATH" XDG_RUNTIME_DIR="$D/run" "$D/script/taos-shell-session" stop >/dev/null 2>&1
    clean
}
# With no client anywhere, the session starts as before (no sign-in component).
phone_with_no_session_client_starts_as_before() {
    setup
    PATH="$D/bin:$PATH" XDG_RUNTIME_DIR="$D/run" TAOS_SHELL_ENV_FILE="$KWIN_DIR/profiles/mobile/shell.env" \
        sh "$KWIN_DIR/../shell/taos-shell-session" status >"$D/out.log" 2>&1
    grep -q taos-launcher "$D/out.log" || { echo "no component list"; show; return 1; }
    ! grep -q taos-session "$D/out.log" || { echo "the sign-in is on the list"; show; return 1; }
    clean
}
# KDE's own rule: without [$i] the account's ~/.config/kscreenlockerrc wins, and Autolock=false there leaves a dark phone open.
lock_settings_cannot_be_overridden() {
    [ "$(grep '^\[' "$KWIN_DIR/profiles/mobile/kscreenlockerrc")" = '[Daemon][$i]' ] && grep -qx 'Autolock=true' "$KWIN_DIR/profiles/mobile/kscreenlockerrc"
}
home_button_puts_the_apps_away_then_resets_home() {
    setup
    PATH="$D/bin:$PATH" sh "$KWIN_DIR/session/taos-home"
    [ "$(cat "$D/events.log")" = "taos-window home
taos-launcher show" ] || { show; return 1; }
    clean
}
desktop_is_unchanged() {
    setup
    start
    wait_for '^taos-shell-session start' || return 1
    stop_and_wait
    has '^taos-kwin-seed' && has '^taos-kwin-display apply' && hasnt '--lockscreen' && hasnt 'taos-screen-guard' \
        && hasnt 'profiles/mobile' && hasnt '^busctl' || return 1
    clean
}
desktop_end_with_status_0_stays_0() {
    setup
    KWIN_STUB_QUIT=1 KWIN_STUB_RC=0 session; rc_is $? 0 || return 1
    clean
}

mobile_locks_internal_panel_rotation() {
    setup
    cat >"$D/bin/kscreen-doctor" <<'SH'
#!/bin/sh
case "$1" in
-j) cat <<'JSON'
{"outputs":[{"name":"HDMI-1","connected":true,"type":6},{"name":"DSI-1","connected":true,"type":7,"modes":[{"id":"1","name":"1080x2400@60","refreshRate":59.99,"size":{"height":2400,"width":1080}}],"pos":{"x":0,"y":0},"priority":1,"rotation":1,"scale":2,"size":{"height":2400,"width":1080},"currentModeId":"10","enabled":true,"id":1,"clones":[]}]}
JSON
;;
*) echo "kscreen-doctor $*" >>"$EVENTS_LOG" ;;
esac
SH
    sed -i "s|\$EVENTS_LOG|$D/events.log|g" "$D/bin/kscreen-doctor"
    chmod 755 "$D/bin/kscreen-doctor"
    run_until_shell mobile || return 1
    wait_for '^kscreen-doctor output.DSI-1.autoRotatePolicy.never output.DSI-1.rotation.none$' || return 1
    stop_and_wait
    [ "$(grep -c '^kscreen-doctor output\.' "$D/events.log")" -eq 1 ] || { echo "wrong number of kscreen-doctor output commands"; show; return 1; }
    clean
}

mobile_locks_panel_rotation_by_name_when_type_is_string() {
    setup
    cat >"$D/bin/kscreen-doctor" <<'SH'
#!/bin/sh
case "$1" in
-j) cat <<'JSON'
{"outputs":[{"name":"DSI-1","connected":true,"type":"Panel"}]}
JSON
;;
*) echo "kscreen-doctor $*" >>"$EVENTS_LOG" ;;
esac
SH
    sed -i "s|\$EVENTS_LOG|$D/events.log|g" "$D/bin/kscreen-doctor"
    chmod 755 "$D/bin/kscreen-doctor"
    run_until_shell mobile || return 1
    wait_for '^kscreen-doctor output.DSI-1.autoRotatePolicy.never output.DSI-1.rotation.none$' || return 1
    stop_and_wait
    clean
}
desktop_does_not_touch_rotation() {
    setup
    cat >"$D/bin/kscreen-doctor" <<'SH'
#!/bin/sh
echo "kscreen-doctor $*" >>"$EVENTS_LOG"
[ "$1" = -j ] && echo '{"outputs":[]}'
exit 0
SH
    sed -i "s|\$EVENTS_LOG|$D/events.log|g" "$D/bin/kscreen-doctor"
    chmod 755 "$D/bin/kscreen-doctor"
    run_until_shell desktop || return 1
    stop_and_wait
    hasnt '^kscreen-doctor output\.' || return 1
    clean
}
hanging_kscreen_doctor_does_not_hold_mobile_session() {
    setup
    cat >"$D/bin/kscreen-doctor" <<'SH'
#!/bin/sh
echo "kscreen-doctor $*" >>"$EVENTS_LOG"
sleep 30
SH
    sed -i "s|\$EVENTS_LOG|$D/events.log|g" "$D/bin/kscreen-doctor"
    chmod 755 "$D/bin/kscreen-doctor"
    run_until_shell mobile || return 1
    stop_and_wait
    has '^taos-shell-session start' || return 1
    clean
}
# The window bridge leaves the window-fit rule out on a phone by this variable.
shell_is_told_the_profile() {
    local p
    for p in mobile desktop; do
        setup
        run_until_shell "$p" || return 1
        wait_for '^shell-profile ' || return 1
        stop_and_wait
        has "^shell-profile $p\$" || return 1
        clean
    done
}

# Icons and launcher entries of apps from Flathub: taOS first, then the person's, then the machine's, each once.
apps_from_flathub_have_their_icons() {
    local u m=/var/lib/flatpak/exports/share given
    for given in /usr/local/share:/usr/share "/var/lib/flatpak/exports/share:/usr/share"; do
        setup; u="$D/home"/.local/share/flatpak/exports/share
        XDG_DATA_DIRS=$given run_until_shell desktop || return 1
        stop_and_wait
        case $given in
        */flatpak/*) has "^data-dirs $D/prefix/share:$u:$m:/usr/share\$" || return 1 ;;
        *) has "^data-dirs $D/prefix/share:$u:$m:/usr/local/share:/usr/share\$" || return 1 ;;
        esac
        clean
    done
}

# A link in a Flathub app is opened by a service that D-Bus starts: it finds the browser only in the folders it is told.
services_know_the_app_folders() {
    setup
    stub "$D/bin/dbus-update-activation-environment" "for v; do case \$v in -*) ;; *) eval \"echo handed \$v=\\\$\$v\" >>'$D/events.log' ;; esac; done"
    # only the inner half runs as on a real computer; every program it calls is a stub
    stub "$D/prefix/bin/taos-kwin-session-inner" "TAOS_KWIN_TEST=0 exec '$D/prefix/bin/taos-kwin-session' inner"
    run_until_shell desktop || return 1
    stop_and_wait
    has "^handed XDG_DATA_DIRS=$D/prefix/share:$D/[^:]*/flatpak/exports/share:/var/lib/flatpak/exports/share:" || return 1
    clean
}

# D-Bus asks for the portal once and waits: a portal that is stopped then must be started again by the session.
portal_starts_again_once_the_display_is_known() {
    local handed stop reset start
    setup
    stub "$D/bin/dbus-update-activation-environment" "echo handed >>'$D/events.log'"
    stub "$D/prefix/bin/taos-kwin-session-inner" "TAOS_KWIN_TEST=0 exec '$D/prefix/bin/taos-kwin-session' inner"
    run_until_shell desktop || return 1
    stop_and_wait
    handed=$(grep -n '^handed' "$D/events.log" | head -n 1 | cut -d: -f1)
    stop=$(grep -n '^systemctl --user stop xdg-desktop-portal.service' "$D/events.log" | head -n 1 | cut -d: -f1)
    reset=$(grep -n '^systemctl --user reset-failed .*xdg-desktop-portal-gtk.service' "$D/events.log" | head -n 1 | cut -d: -f1)
    start=$(grep -n '^systemctl --user start --no-block xdg-desktop-portal.service' "$D/events.log" | head -n 1 | cut -d: -f1)
    [ -n "$handed" ] && [ -n "$stop" ] && [ -n "$reset" ] && [ -n "$start" ] || { show; return 1; }
    [ "$handed" -lt "$stop" ] && [ "$stop" -lt "$reset" ] && [ "$reset" -lt "$start" ] || { show; return 1; }
    # the portal waits for its helpers, and D-Bus still waits for the first ones
    has '^systemctl --user start --no-block xdg-desktop-portal-gtk.service' \
        && has '^systemctl --user start --no-block plasma-xdg-desktop-portal-kde.service' || { show; return 1; }
    clean
}

# The home page lies over the wallpaper: the real supervisor must start it with the phone's own list of parts.
phone_runs_wallpaper() {
    setup
    stub "$D/bin/taos-kwin-wallpaper" 'echo "WALLPAPER" >>"'$D'/events.log"'
    PATH="$D/bin:$PATH" XDG_RUNTIME_DIR="$D/run" TAOS_SHELL_ENV_FILE="$KWIN_DIR/profiles/mobile/shell.env" \
        sh "$KWIN_DIR/../shell/taos-shell-session" start >"$D/out.log" 2>&1
    wait_for '^WALLPAPER' || return 1
    PATH="$D/bin:$PATH" XDG_RUNTIME_DIR="$D/run" sh "$KWIN_DIR/../shell/taos-shell-session" stop >/dev/null 2>&1
    clean
}

# All of them, or only those named on the command line.
[ $# -gt 0 ] || set -- phone_starts_locked_with_its_own_defaults phone_drops_the_logins_rights desktop_drops_the_logins_rights rights_that_cannot_be_dropped_do_not_stop_the_session phone_leaves_config_and_display_alone phone_runs_wallpaper guard_runs_before_the_shell \
    no_guard_means_no_session guard_lost_later_ends_the_session healthy_guard_keeps_the_session two_bad_checks_are_forgiven \
    panel_that_stays_lit_ends_the_session panel_nobody_can_read_ends_the_session guard_that_stands_still_ends_the_session \
    guard_without_health_ends_the_session guard_that_keeps_restarting_ends_the_session old_guard_restarts_are_forgotten \
    kwin_that_does_not_answer_ends_the_session hung_kwin_is_killed asked_stop_kills_a_hung_kwin old_watcher_leaves_a_second_session_alone \
    old_watcher_told_to_stop_leaves_the_second_shell_alone asked_stop_is_a_clean_end hangup_brings_the_previous_shell_back \
    hangup_before_kwin_brings_the_previous_shell_back stop_with_a_hangup_is_a_clean_end \
    phone_end_nobody_asked_for_is_a_failure phone_keeps_kwins_own_error_code unknown_profile_is_refused \
    launcher_is_the_home_screen phone_starts_the_shared_sign_in_from_its_own_folder phone_with_no_session_client_starts_as_before lock_settings_cannot_be_overridden home_button_puts_the_apps_away_then_resets_home logout_brings_the_previous_shell_back \
    desktop_is_unchanged desktop_end_with_status_0_stays_0 shell_is_told_the_profile \
    mobile_locks_internal_panel_rotation mobile_locks_panel_rotation_by_name_when_type_is_string desktop_does_not_touch_rotation hanging_kscreen_doctor_does_not_hold_mobile_session \
    apps_from_flathub_have_their_icons services_know_the_app_folders portal_starts_again_once_the_display_is_known
for t; do
    check "$t" "$t"
done
finish
