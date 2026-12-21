#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# The phone profile of taos-kwin-session (tsk-vnrlsx), end to end with stub programs: KWin, the guard's unit and the
# shell are fakes that write down what they were asked to do. What must hold on a phone:
#   - the session starts locked, and nothing of it is written to ~/.config;
#   - without a running taos-screen-guard there is no session (an OLED panel must not stay lit);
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
    stub "$D/bin/kbuildsycoca6" 'exit 0'
    stub "$D/bin/taos-appgroups" 'exit 0'
    # The guard is "running" while $D/guard-up exists.
    : >"$D/guard-up"
    stub "$D/bin/systemctl" "case \"\$*\" in
*is-active*) [ -e '$D/guard-up' ] ;;
*) echo \"systemctl \$*\" >>'$D/events.log' ;;
esac"
    # KWin: notes its arguments and environment, then runs the inner program and ends with KWIN_STUB_RC when
    # it does, as the real one ends with --exit-with-session. KWIN_STUB_QUIT=1: ends at once.
    stub "$D/bin/kwin_wayland" "echo \"kwin \$*\" >>'$D/events.log'
echo \"config-dirs \$XDG_CONFIG_DIRS\" >>'$D/events.log'
[ -z \"\${KWIN_STUB_QUIT:-}\" ] || exit \"\${KWIN_STUB_RC:-0}\"
while [ \$# -gt 1 ]; do [ \"\$1\" != --exit-with-session ] || inner=\$2; shift; done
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
    env -u TAOS_KWIN_PROFILE PATH="$D/bin:$PATH" HOME="$D/home" XDG_RUNTIME_DIR="$D/run" XDG_CONFIG_DIRS=/etc/xdg \
        TAOS_KWIN_PREFIX="$D/prefix" TAOS_KWIN_TEST=1 TAOS_KWIN_GUARD_SETTLE=0.1 TAOS_KWIN_GUARD_CHECK=0.2 \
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
clean() { rm -rf "$D"; }

phone_starts_locked_with_its_own_defaults() {
    setup
    run_until_shell mobile || return 1
    stop_and_wait
    has '^kwin .*--lockscreen' && has "^config-dirs $D/prefix/share/profiles/mobile:" \
        && has "^systemctl --user restart taos-screen-guard.service" || return 1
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
asked_stop_is_a_clean_end() {
    setup
    run_until_shell mobile || return 1
    stop_and_wait; rc_is $? 0 && has '^taos-shell-session stop' && has '^systemctl --user stop taos-screen-guard.service' || return 1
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
        && hasnt 'profiles/mobile' || return 1
    clean
}
desktop_end_with_status_0_stays_0() {
    setup
    KWIN_STUB_QUIT=1 KWIN_STUB_RC=0 session; rc_is $? 0 || return 1
    clean
}

for t in phone_starts_locked_with_its_own_defaults phone_leaves_config_and_display_alone guard_runs_before_the_shell \
    no_guard_means_no_session guard_lost_later_ends_the_session asked_stop_is_a_clean_end \
    phone_end_nobody_asked_for_is_a_failure phone_keeps_kwins_own_error_code unknown_profile_is_refused \
    launcher_is_the_home_screen home_button_puts_the_apps_away_then_resets_home logout_brings_the_previous_shell_back \
    desktop_is_unchanged desktop_end_with_status_0_stays_0; do
    check "$t" "$t"
done
finish
