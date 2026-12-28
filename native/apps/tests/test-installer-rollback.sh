#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# The installer's backups and rollback, run for real against a fake root with fake binaries. The KWin static
# check is stubbed to pass (this test is about backups and rollback, not the component check):
#  * a backup interrupted half way (a cp that dies) must never be swapped in by the rollback, and must stop the install
#    before anything is replaced;
#  * a complete install can be rolled back, and rolled back again, without "Directory not empty";
#  * after a failed run the next run succeeds.
# Usage: test-installer-rollback.sh <native dir>
set -u
native=${1:?path to the native directory}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/taos-rollback-test.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }
mkdir -p "$tmp/shell" "$tmp/apps" "$tmp/root/opt/taos/shell/bin" "$tmp/root/opt/taos/apps/bin" "$tmp/shim"
for p in taos-bar taos-overview taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-frame taos-notifyd taos-pilld taos-appgroups; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/shell/$p"; chmod 755 "$tmp/shell/$p"
done
for a in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-store taos-projects; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/apps/$a"; chmod 755 "$tmp/apps/$a"
done
# a stub KWin static check that always passes (the real one is tested elsewhere)
printf '#!/bin/sh\nexit 0\n' >"$tmp/kwin-check-pass"; chmod 755 "$tmp/kwin-check-pass"
# what is installed now: a marker file per directory, and a second file so a partial copy is detectable
for d in shell apps; do mkdir -p "$tmp/root/opt/taos/$d/bin"; echo old >"$tmp/root/opt/taos/$d/bin/OLD-MARKER"; echo old2 >"$tmp/root/opt/taos/$d/bin/OLD-MARKER2"; done
export TAOS_KWIN_CHECK="$tmp/kwin-check-pass"
install() { sh "$native/install-desktop.sh" --root "$tmp/root" --shell-build "$tmp/shell" --apps-build "$tmp/apps" >"$tmp/out" 2>&1; }

# 1. a backup that is interrupted half way
cat >"$tmp/shim/cp" <<EOS
#!/bin/sh
last=""; for a in "\$@"; do last=\$a; done
case \$last in
  *.part) /bin/cp "\$@" 2>/dev/null; rm -f "\$last"/OLD-MARKER2 2>/dev/null; exit 1 ;;   # dies after copying part of it
esac
exec /bin/cp "\$@"
EOS
chmod +x "$tmp/shim/cp"
if PATH="$tmp/shim:$PATH" install; then bad "an interrupted backup did not stop the install"; else ok "an interrupted backup stops the install"; fi
[ -e "$tmp/root/opt/taos/shell/bin/OLD-MARKER2" ] && [ ! -e "$tmp/root/opt/taos/shell/bin/taos-bar" ] && ok "nothing was replaced" || bad "the install changed the system after a failed backup"
rb=$(ls "$tmp"/root/opt/taos/desktop-rollback-*.sh 2>/dev/null | tail -n 1)
if [ -n "$rb" ] && sh "$rb" >"$tmp/rb.out" 2>&1; then ok "the rollback of an interrupted run runs"; else bad "rollback failed: $(cat "$tmp/rb.out" 2>/dev/null)"; fi
[ -e "$tmp/root/opt/taos/shell/bin/OLD-MARKER2" ] && [ -e "$tmp/root/opt/taos/shell/bin/OLD-MARKER" ] && ok "the rollback did not swap a partial backup over the good tree" || bad "a partial backup replaced the good tree"
# 2. the next run succeeds, rollback restores, and rolling back twice is safe
sleep 1
install && ok "the run after a failed one succeeds" || { cat "$tmp/out"; bad "third run failed"; }
rb=$(ls "$tmp"/root/opt/taos/desktop-rollback-*.sh | tail -n 1)
[ -e "$tmp/root/opt/taos/shell/bin/taos-bar" ] || bad "install did not put taos-bar"
sh "$rb" >"$tmp/rb1.out" 2>&1 && ok "rollback" || bad "rollback failed: $(cat "$tmp/rb1.out")"
[ -e "$tmp/root/opt/taos/shell/bin/OLD-MARKER2" ] && [ ! -e "$tmp/root/opt/taos/shell/bin/taos-bar" ] && ok "the old tree is back" || bad "the old tree is not back"
sh "$rb" >"$tmp/rb2.out" 2>&1 && ok "rolling back twice is safe (no 'Directory not empty')" || bad "second rollback failed: $(cat "$tmp/rb2.out")"
[ -e "$tmp/root/opt/taos/shell/bin/OLD-MARKER2" ] && ok "still the old tree after the second rollback" || bad "second rollback lost the tree"
exit $fail
