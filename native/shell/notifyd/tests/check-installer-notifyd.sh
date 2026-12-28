#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# install-desktop.sh must never undo a person's notifyd choice:
#   fresh plain install            -> taos-notifyd not in TAOS_SHELL_COMPONENTS
#   --with-notifyd                 -> in
#   opted in, then a plain install -> still in
#   --without-notifyd              -> out (and a later plain install keeps it out)
# Runs the real installer into a fake root with fake binaries.
set -u
here=$(cd "$(dirname "$0")" && pwd)
native=$(cd "$here/../../.." && pwd)
installer=${TAOS_INSTALLER:-$native/install-desktop.sh}   # tests can point at another copy (a red run)
fails=0
ok() { echo "ok: $*"; }
bad() { echo "FAIL: $*"; fails=$((fails + 1)); }

tmp=$(mktemp -d "${TMPDIR:-/tmp}/taos-installer-test.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/shell" "$tmp/apps" "$tmp/root/usr/bin"
for p in taos-bar taos-overview taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-frame taos-notifyd taos-toasts taos-pilld taos-appgroups; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/shell/$p"; chmod 755 "$tmp/shell/$p"
done
for a in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-projects taos-store; do
    printf '#!/bin/sh\nexit 0\n' >"$tmp/apps/$a"; chmod 755 "$tmp/apps/$a"
done
# the program the KWin component's screenshot grant names must exist in the root
printf '#!/bin/sh\nexit 0\n' >"$tmp/root/usr/bin/spectacle"; chmod 755 "$tmp/root/usr/bin/spectacle"

install() { sh "$installer" --root "$tmp/root" --shell-build "$tmp/shell" \
    --apps-build "$tmp/apps" "$@" >"$tmp/out" 2>&1 || { cat "$tmp/out"; bad "install-desktop.sh $* failed"; }; }
line() { grep -E '^TAOS_SHELL_COMPONENTS=' "$tmp/root/etc/taos/shell.env" | tail -n 1; }
has() { line | grep -q 'taos-notifyd'; }
has_toasts() { line | grep -q 'taos-toasts'; }

install
has && bad "a fresh plain install added taos-notifyd: $(line)" || ok "fresh plain install does not add taos-notifyd"
has_toasts && bad "a fresh plain install added taos-toasts: $(line)" || ok "fresh plain install does not add taos-toasts"
install --with-notifyd
has && ok "--with-notifyd adds it" || bad "--with-notifyd did not add it: $(line)"
has_toasts && ok "--with-notifyd adds its popups (taos-toasts)" || bad "--with-notifyd did not add taos-toasts: $(line)"
test -x "$tmp/root/opt/taos/shell/bin/taos-toasts" && ok "taos-toasts is installed when built" || bad "taos-toasts not installed"
install
has && ok "a plain install after opting in keeps it" || bad "a plain install removed the person's choice: $(line)"
has_toasts && ok "a plain install keeps taos-toasts with it" || bad "a plain install dropped taos-toasts: $(line)"
install --without-notifyd
has && bad "--without-notifyd left it in: $(line)" || ok "--without-notifyd removes it"
has_toasts && bad "--without-notifyd left taos-toasts in: $(line)" || ok "--without-notifyd removes taos-toasts too"
install
has && bad "a plain install re-added it after --without-notifyd: $(line)" || ok "a plain install after --without-notifyd keeps it out"

# The Bluetooth command is an optional piece: a build without it installs, a build with it installs it.
install
test -e "$tmp/root/opt/taos/shell/bin/taos-bluetooth" && bad "taos-bluetooth installed without being built" || ok "a build without taos-bluetooth installs"
printf '#!/bin/sh\nexit 0\n' >"$tmp/shell/taos-bluetooth"; chmod 755 "$tmp/shell/taos-bluetooth"
install
test -x "$tmp/root/opt/taos/shell/bin/taos-bluetooth" && ok "taos-bluetooth is installed when built" || bad "taos-bluetooth not installed"

# Plugin packages are offered on the system (for the Store), never installed into anyone's home.
mkdir -p "$tmp/shell/plugin-packages/org.example.demo/bin"
printf '{"schemaVersion":1}\n' >"$tmp/shell/plugin-packages/org.example.demo/manifest.json"
printf '#!/bin/sh\nexit 0\n' >"$tmp/shell/plugin-packages/org.example.demo/bin/engine"; chmod 755 "$tmp/shell/plugin-packages/org.example.demo/bin/engine"
install
test -f "$tmp/root/usr/share/taos/plugin-packages/org.example.demo/manifest.json" && ok "plugin packages are offered in usr/share/taos/plugin-packages" || bad "plugin package not offered"
test -x "$tmp/root/usr/share/taos/plugin-packages/org.example.demo/bin/engine" && ok "a package keeps its engine executable" || bad "package engine not executable"
find "$tmp/root" -path '*/.local/share/taos/plugins*' | grep -q . && bad "a plugin was installed into a home folder" || ok "no plugin is installed for anyone"

[ "$fails" -eq 0 ] || { echo "$fails failure(s)"; exit 1; }
echo "all installer notifyd checks passed"
