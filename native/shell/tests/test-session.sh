#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Tests for taos-shell-session using a stub component. Usage: test-session.sh <path to taos-shell-session>
set -u
SESSION=${1:?path to taos-shell-session}
fail=0
ok() { printf 'ok   - %s\n' "$1"; }
bad() { printf 'FAIL - %s\n' "$1"; fail=1; }
check() { # description, command...
    d=$1; shift
    if "$@"; then ok "$d"; else bad "$d"; fi
}

T=$(mktemp -d "${TMPDIR:-/tmp}/taos-session-test.XXXXXX") || exit 1
cleanup() {
    for f in "$T"/run/taos-shell/*.pid; do
        [ -e "$f" ] || continue
        p=$(head -n 1 "$f")
        [ -n "$p" ] && kill "$p" 2>/dev/null
    done
    rm -rf "$T"
}
trap cleanup EXIT

mkdir -p "$T/bin" "$T/run"
chmod 700 "$T/run"

# sleep stand-in: records its argument and returns at once
cat >"$T/fakesleep" <<EOS
#!/bin/sh
echo "\$1" >>"$T/sleeps"
EOS
chmod +x "$T/fakesleep"

# stub component: behaviour chosen by the file "$T/mode"
cat >"$T/bin/stubc" <<EOS
#!/bin/sh
echo run >>"$T/runs"
echo "\${TAOS_TEST_MARK:-unset}" >"$T/mark"
mode=\$(cat "$T/mode")
case \$mode in
    fail) exit 3 ;;
    clean) exit 0 ;;
    cleanonce)
        n=\$(wc -l <"$T/runs")
        [ "\$n" -le 1 ] && exit 0 ;;
    failtwice)
        n=\$(wc -l <"$T/runs")
        [ "\$n" -le 2 ] && exit 1 ;;
esac
trap 'kill \$p 2>/dev/null; exit 0' TERM
sleep 1000 >/dev/null 2>&1 &
p=\$!
wait \$p
EOS
chmod +x "$T/bin/stubc"

export XDG_RUNTIME_DIR="$T/run"
export TAOS_SHELL_BIN_DIR="$T/bin"
export TAOS_SHELL_COMPONENTS=stubc
export TAOS_SHELL_SLEEP_CMD="$T/fakesleep"
export TAOS_SHELL_ENV_FILE="$T/shell.env"
export TAOS_SHELL_NO_AGENT=1   # the password agent has its own case below
printf 'TAOS_TEST_MARK=from-env-file\n' >"$T/shell.env"
STATE="$T/run/taos-shell"

wait_for() { # seconds, test command...
    n=$(( $1 * 10 )); shift
    while [ "$n" -gt 0 ]; do
        "$@" && return 0
        sleep 0.1
        n=$((n - 1))
    done
    return 1
}
count_lines() { [ -e "$1" ] && wc -l <"$1" | tr -d ' ' || echo 0; }
reset() { rm -f "$T/runs" "$T/sleeps" "$T/mark"; }

# 1. always failing: backoff 1 2 5 30 30..., gives up at the 10th failure
echo fail >"$T/mode"; reset
"$SESSION" start 2>"$T/err1"
check "gives up after repeated failures" wait_for 15 test -e "$STATE/stubc.gaveup"
check "component ran exactly 10 times" test "$(count_lines "$T/runs")" = 10
check "backoff schedule is 1 2 5 30 30 30 30 30 30" test "$(tr '\n' ' ' <"$T/sleeps")" = "1 2 5 30 30 30 30 30 30 "
check "give-up is logged clearly" grep -q "giving up" "$T/err1"
check "status reports gave up" sh -c '"$0" status | grep -q "stubc: gave up"' "$SESSION"
check "env file reaches the component" test "$(cat "$T/mark")" = from-env-file
"$SESSION" stop 2>/dev/null
check "stop clears gave-up marker and pidfiles" sh -c '! ls "$0"/stubc.* "$0"/supervisor-* >/dev/null 2>&1' "$STATE"

# 1b. after giving up the supervisor tells the person and tries again later (it never stays dead for good)
echo fail >"$T/mode"; reset; rm -f "$T/notified"
cat >"$T/notify" <<'EON'
#!/bin/sh
printf '%s\n' "$*" >>"$TAOS_TEST_NOTIFIED"
EON
chmod +x "$T/notify"
TAOS_TEST_NOTIFIED="$T/notified" TAOS_SHELL_NOTIFY_CMD="$T/notify" TAOS_SHELL_GIVEUP_RETRY=1 "$SESSION" start 2>"$T/err1b"
check "gives up, then retries after the wait (runs again beyond 10)" wait_for 20 sh -c 'test "$(wc -l <"$0" | tr -d " ")" -gt 10' "$T/runs"
check "the person is told it gave up" sh -c 'grep -q "stubc" "$0" && grep -qi "gave up\|stopped" "$0"' "$T/notified"
check "the retry is logged" grep -q "retrying" "$T/err1b"
check "a second give-up in the same outage does not notify again" sh -c 'n=$(wc -l <"$0" | tr -d " "); [ "$n" = 1 ]' "$T/notified" \
    && check "(after a second cycle)" wait_for 25 sh -c 'test "$(wc -l <"$0" | tr -d " ")" -gt 20' "$T/runs" \
    && check "still one notice after two cycles" sh -c 'test "$(wc -l <"$0" | tr -d " ")" = 1' "$T/notified"
"$SESSION" stop 2>/dev/null

# 1c. no second sign-in service beside the interim one
mkdir -p "$T/bin2"
printf '#!/bin/sh\n[ "$1 $2 $3" = "--user is-active --quiet" ] && [ -e "%s/interim-active" ] && exit 0\nexit 3\n' "$T" >"$T/fakesystemctl"; chmod +x "$T/fakesystemctl"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/taos-session"; chmod +x "$T/bin/taos-session"
: >"$T/interim-active"
TAOS_SHELL_COMPONENTS="stubc" TAOS_SHELL_SYSTEMCTL="$T/fakesystemctl" PATH="$T/bin:$PATH" "$SESSION" start 2>"$T/err1c"
check "taos-session is not started beside the interim unit" grep -q "not starting a second one" "$T/err1c"
check "no supervisor for taos-session exists" sh -c '! ls "$0"/supervisor-taos-session.pid >/dev/null 2>&1' "$STATE"
"$SESSION" stop 2>/dev/null
rm -f "$T/interim-active"

# 1d. found in the shell's own folder, also when that is not in PATH; never started where it is switched off
echo run >"$T/mode"; reset
"$SESSION" start 2>"$T/err1d"
check "taos-session beside the shell is started" wait_for 10 grep -q "taos-session exited cleanly" "$T/err1d"
"$SESSION" stop 2>/dev/null
reset
TAOS_SHELL_NO_SSO=1 "$SESSION" start 2>"$T/err1d2"
check "no taos-session where it is switched off" sh -c '! grep -q taos-session "$0" && ! ls "$1"/supervisor-taos-session.pid >/dev/null 2>&1' "$T/err1d2" "$STATE"
"$SESSION" stop 2>/dev/null
rm -f "$T/bin/taos-session"

# 2. crash twice, then run: restarts counted, then stop by pidfile
echo failtwice >"$T/mode"; reset
"$SESSION" start 2>"$T/err2"
check "recovers after two crashes" wait_for 15 sh -c 'test -e "$0/stubc.pid" && test "$(wc -l <"$1" | tr -d " ")" = 3' "$STATE" "$T/runs"
check "two restarts with delays 1 then 2" test "$(tr '\n' ' ' <"$T/sleeps")" = "1 2 "
check "status says running" sh -c '"$0" status | grep -q "stubc: running"' "$SESSION"
cpid=$(head -n 1 "$STATE/stubc.pid"); spid=$(head -n 1 "$STATE/supervisor-stubc.pid")
check "pidfiles name live processes" sh -c 'kill -0 "$0" && kill -0 "$1"' "$cpid" "$spid"
"$SESSION" start 2>"$T/err2b"
check "second start does not duplicate" grep -q "already supervised" "$T/err2b"
"$SESSION" stop 2>/dev/null
check "stop ends the component" sh -c '! kill -0 "$0" 2>/dev/null' "$cpid"
check "stop ends the supervisor" sh -c '! kill -0 "$0" 2>/dev/null' "$spid"
check "stop removes pidfiles" test ! -e "$STATE/stubc.pid" -a ! -e "$STATE/supervisor-stubc.pid"
check "status says stopped after stop" sh -c '"$0" status | grep -q "stubc: stopped"' "$SESSION"

# 3. a clean exit is restarted (the dock once vanished for 70 s after exiting 0)
echo cleanonce >"$T/mode"; reset
"$SESSION" start 2>"$T/err3"
check "clean exit is restarted and stays up" wait_for 10 sh -c 'test -e "$0/stubc.pid" && test "$(wc -l <"$1" | tr -d " ")" = 2' "$STATE" "$T/runs"
check "clean exit is logged with its status" grep -q "exited with status 0" "$T/err3"
check "clean exit is not called final" sh -c '! grep -q "not restarting" "$0"' "$T/err3"
check "clean restart backed off 1 s" test "$(tr '\n' ' ' <"$T/sleeps")" = "1 "
"$SESSION" stop 2>/dev/null

# 3b. a component that keeps exiting 0 is a crash loop too: backs off, gives up with a notice
echo clean >"$T/mode"; reset
"$SESSION" start 2>"$T/err3b"
check "clean-exit loop gives up" wait_for 15 test -e "$STATE/stubc.gaveup"
check "clean-exit loop ran 10 times" test "$(count_lines "$T/runs")" = 10
check "clean-exit loop backs off 1 2 5 30 ..." test "$(tr '\n' ' ' <"$T/sleeps")" = "1 2 5 30 30 30 30 30 30 "
check "clean-exit loop give-up is logged" grep -q "giving up" "$T/err3b"
"$SESSION" stop 2>/dev/null

# 3c. an explicit stop of one component is final: no restart, supervisor gone
echo run >"$T/mode"; reset
"$SESSION" start 2>"$T/err3c"
check "component up before stop" wait_for 10 test -e "$STATE/stubc.pid"
cpid=$(head -n 1 "$STATE/stubc.pid"); spid=$(head -n 1 "$STATE/supervisor-stubc.pid")
"$SESSION" stop stubc 2>"$T/err3c2"
sleep 0.5
check "stop <name> ends the component" sh -c '! kill -0 "$0" 2>/dev/null' "$cpid"
check "stop <name> ends the supervisor" sh -c '! kill -0 "$0" 2>/dev/null' "$spid"
check "stop <name> is not restarted" test "$(count_lines "$T/runs")" = 1
check "stop <name> leaves no gave-up marker" test ! -e "$STATE/stubc.gaveup"

# 3d. one-shot components (sign-in service, plugin host) keep clean-exit-is-final
cat >"$T/bin/taos-session" <<EOS
#!/bin/sh
echo run >>"$T/sso-runs"
exit 0
EOS
chmod +x "$T/bin/taos-session"
echo run >"$T/mode"; reset; rm -f "$T/sso-runs"
TAOS_SHELL_COMPONENTS="taos-session" "$SESSION" start 2>"$T/err3d"
check "one-shot clean exit is final" wait_for 10 grep -q "exited cleanly; not restarting" "$T/err3d"
sleep 0.3
check "one-shot ran once" test "$(count_lines "$T/sso-runs")" = 1
TAOS_SHELL_COMPONENTS="taos-session" "$SESSION" stop 2>/dev/null
rm -f "$T/bin/taos-session"

# 4. reserved interface
"$SESSION" screen-off 2>"$T/e4"; rc=$?
check "screen-off exits 0" test "$rc" = 0
check "screen-off says not implemented" grep -q "not implemented" "$T/e4"
"$SESSION" screen-on 2>"$T/e5"; rc=$?
check "screen-on exits 0 with note" sh -c 'test "$0" = 0 && grep -q "not implemented" "$1"' "$rc" "$T/e5"
"$SESSION" bogus 2>/dev/null; rc=$?
check "unknown command exits 2" test "$rc" = 2

# 6. tied to its desktop session: a supervisor from an ended session stops,
#    and a new session replaces a leftover supervisor at once
echo run >"$T/mode"; reset
sleep 1000 >/dev/null 2>&1 & fakecomp1=$!
TAOS_SHELL_SESSION_PID=$fakecomp1 "$SESSION" start 2>"$T/err6"
check "session 1 component running" wait_for 10 test -e "$STATE/stubc.pid"
sp1=$(head -n 1 "$STATE/supervisor-stubc.pid"); cp1=$(head -n 1 "$STATE/stubc.pid")
check "supervisor records its session" test "$(cat "$STATE/supervisor-stubc.session")" = "$fakecomp1"
sleep 1000 >/dev/null 2>&1 & fakecomp2=$!
TAOS_SHELL_SESSION_PID=$fakecomp2 "$SESSION" start 2>"$T/err6b"
check "new session replaces the leftover supervisor" grep -q "replacing the supervisor from an earlier session" "$T/err6b"
check "old supervisor is gone" wait_for 10 sh -c '! kill -0 "$0" 2>/dev/null' "$sp1"
check "old component is gone" wait_for 10 sh -c '! kill -0 "$0" 2>/dev/null' "$cp1"
check "new session component running" wait_for 10 sh -c 'test -e "$0/stubc.pid" && test "$(cat "$0/supervisor-stubc.session")" = "$1"' "$STATE" "$fakecomp2"
# the compositor of session 2 ends and the component crashes: no restart
cp2=$(head -n 1 "$STATE/stubc.pid"); sp2=$(head -n 1 "$STATE/supervisor-stubc.pid")
kill "$fakecomp2" 2>/dev/null; wait "$fakecomp2" 2>/dev/null
kill -9 "$cp2" 2>/dev/null
check "supervisor of an ended session exits" wait_for 10 sh -c '! kill -0 "$0" 2>/dev/null' "$sp2"
check "says why it stopped" wait_for 5 grep -q "desktop session (compositor pid $fakecomp2) has ended" "$T/err6b"
kill "$fakecomp1" 2>/dev/null
"$SESSION" stop 2>/dev/null

# 7. the plugin host starts with the session when it is installed, as `taos-plugins host`
cat >"$T/bin/taos-plugins" <<EOS
#!/bin/sh
echo "\$*" >"$T/plugins-args"
trap 'kill \$p 2>/dev/null; exit 0' TERM
sleep 1000 >/dev/null 2>&1 &
p=\$!
wait \$p
EOS
chmod +x "$T/bin/taos-plugins"
echo run >"$T/mode"; reset
"$SESSION" start 2>"$T/err7"
check "plugin host started with the session" wait_for 10 test -e "$T/plugins-args"
check "plugin host runs as the host" test "$(cat "$T/plugins-args")" = host
"$SESSION" stop 2>/dev/null
rm -f "$T/plugins-args"
TAOS_SHELL_NO_PLUGINS=1 "$SESSION" start 2>"$T/err7b"
check "component still runs with the plugin host left out" wait_for 10 test -e "$STATE/stubc.pid"
sleep 0.5
check "TAOS_SHELL_NO_PLUGINS leaves it out" test ! -e "$T/plugins-args"
"$SESSION" stop 2>/dev/null
rm -f "$T/bin/taos-plugins"

# 8. first-run autostart: taos-setup launches at the first graphical login while
#    first-run is incomplete, and never after (fix round item 3, lead msg 10052).
#    The gate is a marker file (TAOS_FIRST_RUN_MARKER, default
#    /var/lib/taos/first-run-pending): present = first run incomplete = launch
#    taos-setup; absent = setup done = never launch.
cat >"$T/bin/taos-setup" <<EOS
#!/bin/sh
echo "\$*" >"$T/setup-args"
trap 'kill \$p 2>/dev/null; exit 0' TERM
sleep 1000 >/dev/null 2>&1 &
p=\$!
wait \$p
EOS
chmod +x "$T/bin/taos-setup"
export TAOS_FIRST_RUN_MARKER="$T/first-run-pending"

# 8a. first run incomplete (marker present): taos-setup is launched
: >"$TAOS_FIRST_RUN_MARKER"
echo run >"$T/mode"; reset; rm -f "$T/setup-args"
TAOS_SHELL_COMPONENTS=stubc "$SESSION" start 2>"$T/err8"
check "taos-setup launches at first login (marker present)" wait_for 10 test -e "$T/setup-args"
check "taos-setup is supervised (a supervisor pidfile exists)" wait_for 10 test -e "$STATE/supervisor-taos-setup.pid"
"$SESSION" stop 2>/dev/null
rm -f "$T/setup-args"

# 8b. setup complete (marker absent): taos-setup is NEVER launched
rm -f "$TAOS_FIRST_RUN_MARKER"
reset; rm -f "$T/setup-args"
TAOS_SHELL_COMPONENTS=stubc "$SESSION" start 2>"$T/err8b"
check "stubc still runs after setup" wait_for 10 test -e "$STATE/stubc.pid"
sleep 0.5
check "taos-setup is NOT launched after setup (marker absent)" test ! -e "$T/setup-args"
check "no taos-setup supervisor after setup" sh -c '! ls "$0"/supervisor-taos-setup.pid >/dev/null 2>&1' "$STATE"
"$SESSION" stop 2>/dev/null

# 8c. the gate is found by name: an install without taos-setup is unchanged
rm -f "$T/bin/taos-setup"
: >"$TAOS_FIRST_RUN_MARKER"
reset
TAOS_SHELL_COMPONENTS=stubc "$SESSION" start 2>"$T/err8c"
check "stubc runs with no taos-setup installed" wait_for 10 test -e "$STATE/stubc.pid"
check "no taos-setup supervisor without the app" sh -c '! ls "$0"/supervisor-taos-setup.pid >/dev/null 2>&1' "$STATE"
"$SESSION" stop 2>/dev/null
rm -f "$TAOS_FIRST_RUN_MARKER"

# 9. started through a link in another folder, the programs beside the real script are found
mkdir -p "$T/real" "$T/links"
cp "$SESSION" "$T/real/taos-shell-session"; chmod +x "$T/real/taos-shell-session"
cp "$T/bin/stubc" "$T/real/stublink"
ln -s "$T/real/taos-shell-session" "$T/links/taos-shell-session"
echo run >"$T/mode"; reset
(unset TAOS_SHELL_BIN_DIR; TAOS_SHELL_COMPONENTS=stublink "$T/links/taos-shell-session" start 2>"$T/err9")
check "a program beside the script is found when it is started through a link" wait_for 10 test -e "$STATE/stublink.pid"
(unset TAOS_SHELL_BIN_DIR; TAOS_SHELL_COMPONENTS=stublink "$T/links/taos-shell-session" stop 2>/dev/null)

# 10. a program that moved while it was down is found at its new place
mkdir -p "$T/path"
cat >"$T/real/stubmove" <<EOS
#!/bin/sh
mv "$T/real/stubmove" "$T/path/stubmove"
printf '#!/bin/sh\necho moved >>"$T/moved"\nexec sleep 1000\n' >"$T/path/stubmove"
exit 1
EOS
chmod +x "$T/real/stubmove"; reset
(unset TAOS_SHELL_BIN_DIR; PATH="$T/path:$PATH" TAOS_SHELL_COMPONENTS=stubmove "$T/links/taos-shell-session" start 2>"$T/err10")
check "a program that moved is started at its new place" wait_for 10 test -s "$T/moved"
(unset TAOS_SHELL_BIN_DIR; TAOS_SHELL_COMPONENTS=stubmove "$T/links/taos-shell-session" stop 2>/dev/null)

# 5. the script never signals by name
# the password agent: supervised when installed, and left alone once it says there is nothing to start
printf '#!/bin/sh\nexit 0\n' >"$T/bin/taos-polkit-agent"; chmod +x "$T/bin/taos-polkit-agent"
echo run >"$T/mode"; "$SESSION" stop >/dev/null 2>&1; reset
TAOS_SHELL_NO_AGENT= "$SESSION" start 2>"$T/err-agent"
check "an installed password agent is started, and its clean exit is final" \
    wait_for 10 grep -q "taos-polkit-agent exited cleanly; not restarting" "$T/err-agent"
TAOS_SHELL_NO_AGENT= "$SESSION" stop >/dev/null 2>&1
rm -f "$T/bin/taos-polkit-agent"

check "no pkill or killall in the script" sh -c '! grep -E "(^|[^A-Za-z_-])(pkill|killall)([^A-Za-z_-]|$)" "$0"' "$SESSION"
check "script is POSIX sh" sh -c 'head -n 1 "$0" | grep -q "^#!/bin/sh"' "$SESSION"

exit $fail
