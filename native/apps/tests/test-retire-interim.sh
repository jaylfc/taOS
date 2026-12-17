#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# retire-interim-signin.sh with stub systemctl, systemd-run and taos-session: the REAL handover sequence. The stubs behave
# like the real ones where it matters: `taos-session acquire` is refused while another service holds the session (a fresh
# process finds a session it does not own), and the session is held by exactly one of the interim unit and the installed
# service. Usage: test-retire-interim.sh <native/retire-interim-signin.sh>
set -u
TOOL=${1:?path to retire-interim-signin.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/taos-retire-test.XXXXXX") || exit 1
trap 'for p in $(cat "$T"/pids 2>/dev/null); do kill "$p" 2>/dev/null; done; rm -rf "$T"' EXIT
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }
S=$T/s; mkdir -p "$S" "$T/root/usr/local/bin" "$T/root/opt/taos/apps/lib/sso-20261203" "$T/state"
cat >"$T/systemctl" <<EOS
#!/bin/sh
case "\$*" in
  *is-active*) [ -e "$S/interim-active" ] ;;
  *"show -p ExecStart"*) [ -e "$S/no-execstart" ] || echo "{ path=/usr/local/bin/taos-session ; argv[]=/usr/local/bin/taos-session sso ; ignore_errors=no ; start_time=[n/a] }" ;;
  *stop*) rm -f "$S/interim-active"; echo stop >>"$S/calls" ;;
esac
EOS
cat >"$T/systemd-run" <<EOS
#!/bin/sh
echo "\$*" >>"$S/sdrun.log"; : >"$S/interim-active"
EOS
cat >"$T/root/usr/local/bin/taos-session" <<EOS
#!/bin/sh
case "\$1" in
  status) [ -e "$S/interim-active" ] || [ -e "$S/new-running" ] ;;
  acquire) [ -e "$S/interim-active" ] && exit 1; [ -e "$S/new-running" ] ;;   # a session held by the other service: refused
esac
EOS
chmod +x "$T/systemctl" "$T/systemd-run" "$T/root/usr/local/bin/taos-session"
export TAOS_RETIRE_SYSTEMCTL=$T/systemctl TAOS_RETIRE_SYSTEMD_RUN=$T/systemd-run TAOS_RETIRE_STATE_DIR=$T/state TAOS_RETIRE_WAIT=2
me=$(id -un)
start_cmd_ok="touch $S/new-running; sh -c 'sleep 60' _supervise taos-session & echo \$! >$T/state/supervisor-taos-session.pid; echo \$! >>$T/pids"
reset() { rm -rf "$S"/*; : >"$S/interim-active"; mkdir -p "$T/root/opt/taos/apps/lib/sso-20261203"; rm -f "$T/state"/*; }
run() { sh "$TOOL" --user "$me" --root "$T/root" "$@" >"$T/out" 2>&1; }

reset
TAOS_RETIRE_START_CMD=$start_cmd_ok run
rc=$?
[ "$rc" -eq 0 ] && ok "hands over while the interim service works (acquire alone would have been refused)" || { bad "handover failed ($rc): $(cat "$T/out")"; }
[ ! -e "$S/interim-active" ] && ok "the interim unit was stopped" || bad "the interim unit is still active"
[ ! -d "$T/root/opt/taos/apps/lib/sso-20261203" ] && ok "the interim copy was removed" || bad "the interim copy is still there"

reset
TAOS_RETIRE_START_CMD="true" run
rc=$?
[ "$rc" -eq 1 ] && ok "refuses when the installed service never reports a session" || bad "expected exit 1, got $rc"
[ -e "$S/interim-active" ] && grep -q "taos-session sso" "$S/sdrun.log" && ok "the interim unit was started again from its recorded command" || bad "the interim unit was not put back"
[ -d "$T/root/opt/taos/apps/lib/sso-20261203" ] && ok "nothing was removed" || bad "the interim copy was removed after a failed handover"

reset; : >"$S/no-execstart"
TAOS_RETIRE_START_CMD=$start_cmd_ok run
rc=$?
[ "$rc" -eq 1 ] && [ -e "$S/interim-active" ] && [ ! -e "$S/calls" ] && ok "an unreadable interim command stops before anything is touched" || bad "unreadable ExecStart: rc=$rc"

reset; rm -f "$S/interim-active"; : >"$S/new-running"
run
rc=$?
[ "$rc" -eq 0 ] && [ ! -d "$T/root/opt/taos/apps/lib/sso-20261203" ] && ok "with no interim unit running and the installed one holding the session, the copy is removed" || bad "no-interim case: rc=$rc"
exit $fail
