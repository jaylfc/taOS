#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# run-lock-tests.sh: run tst_lock.qml against the phone lock package with the stub controller.
# Needs qmltestrunner (Qt 6 declarative tools) and python3; the PR runs it in a Debian 13 container.
#   LOCK_MUTATE=latch_end|weather_stale|weather_status|retry_at_once|idle_never|no_prompt|relock_ignored|
#               learns_from_wrong|two_refusals|delay_forgets|button_stays_away   run against a deliberately broken copy (must FAIL)
#   LOCK_SKELETON=1                                      run against an empty LockScreen (the red run)
set -u
here=$(cd "$(dirname "$0")" && pwd)
pkg=$here/../../lock/mobile/org.taos.mobileshell
runner=${QMLTESTRUNNER:-$(command -v qmltestrunner || command -v qmltestrunner6 || echo /usr/lib/qt6/bin/qmltestrunner)}
work=$(mktemp -d "${TMPDIR:-/tmp}/taos-lock-test.XXXXXX")
port=17969
mkdir -p "$work/tests" "$work/lock/mobile" "$work/home"
cp -r "$here" "$work/tests/lock-mobile"
cp -r "$pkg" "$work/lock/mobile/org.taos.mobileshell"
ls_qml=$work/lock/mobile/org.taos.mobileshell/contents/lockscreen/LockScreen.qml

mutate() {  # mutate OLD NEW: replace exactly one occurrence or stop
    python3 -I - "$ls_qml" "$1" "$2" <<'PY'
import sys
path, old, new = sys.argv[1:4]
s = open(path).read()
if s.count(old) != 1:
    sys.exit("mutation did not apply: %r occurs %d times" % (old, s.count(old)))
open(path, "w").write(s.replace(old, new))
PY
}
case "${LOCK_MUTATE:-}" in
    "") ;;
    latch_end) mutate "if (startedInFeed) return" "if (root.pointInFeed(point.scenePosition.x, point.scenePosition.y)) return" || exit 3
               mutate "var dy = y1 - y0, dx = x1 - x0" "var dy = point.scenePosition.y - y0, dx = point.scenePosition.x - x0" || exit 3 ;;
    weather_stale) mutate "}, function () { root.weather = null })" "}, function () { })" || exit 3 ;;
    weather_status) mutate "if (xhr.status !== 200) { fail(); return }" "" || exit 3 ;;
    retry_at_once) mutate "            retryTimer.restart()" "            root.auth.startAuthenticating()" || exit 3 ;;
    idle_never) mutate "running: root.keypadOpen && !root.authBusy" "running: false" || exit 3 ;;
    no_prompt) mutate "!root.auth.hadPrompt" "false" || exit 3 ;;
    relock_ignored) mutate "if (locked) { root.closeKeypad(); root.locked = false }" "" || exit 3 ;;
    learns_from_wrong) mutate "            if (tried && root._sentByItself) root._autoRefused++" "            pinMemory.pinLength = root._sentLength" || exit 3 ;;
    two_refusals) mutate "&& _autoRefused < 2" "" || exit 3 ;;
    delay_forgets) mutate "            Qt.callLater(root.checkByItself)      // a whole PIN typed during the delay" "" || exit 3 ;;
    button_stays_away) mutate "onTriggered: root._digitsStand = true" "onTriggered: {}" || exit 3 ;;
    *) echo "unknown LOCK_MUTATE" >&2; exit 3 ;;
esac
if [ "${LOCK_SKELETON:-}" = 1 ]; then
    printf 'import QtQuick\nItem { property string dataBase; property var auth; property bool quitOnUnlock; property bool tickClock; property int fetchTimeoutMs; property bool autoFetch }\n' >"$ls_qml"
fi

python3 -I "$here/stub_server.py" "$port" &
srv=$!
cleanup() { kill "$srv" 2>/dev/null; rm -rf "$work"; }
trap cleanup EXIT
python3 -I - "$port" <<'PY' || { echo "run-lock-tests.sh: the stub controller did not start" >&2; exit 3; }
import socket, sys, time
end = time.monotonic() + 60
while time.monotonic() < end:
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0:
            sys.exit(0)
    time.sleep(0.1)
sys.exit(1)
PY
# HOME: the lock screen keeps the length of the PIN there. The tests read that file back.
HOME=$work/home QML_XHR_ALLOW_FILE_READ=1 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software "$runner" -input "$work/tests/lock-mobile/tst_lock.qml"
