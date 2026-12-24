#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# A new app is only a new folder: install-apps.sh discovers apps from desktop files,
# so an extra desktop file and its binary are installed with no installer change.
# Usage: test-app-registration.sh <install-apps.sh> <apps-dir>
set -u
INSTALL=${1:?path to install-apps.sh}
APPS=${2:?path to native/apps}
T=$(mktemp -d "${TMPDIR:-/tmp}/taos-app-reg.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }

# a temporary copy of native/apps with one extra desktop file and its dummy binary
cp -R "$APPS" "$T/apps"
cat >"$T/apps/desktop/my.taos.extra.desktop" <<'DESK'
[Desktop Entry]
Type=Application
Version=1.5
Name=Extra
Comment=An extra app added after the installer was written
Exec=taos-extra %U
Icon=my.taos.extra
Terminal=false
Categories=Utility;
StartupWMClass=my.taos.extra
X-taOS-AppId=my.taos.extra
DESK

mkdir -p "$T/bin"
# dummy executables for the current eleven and the extra one
for n in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-projects taos-task taos-store taos-survival taos-setup taos-extra; do
    printf '#!/bin/sh\nexit 0\n' >"$T/bin/$n"
    chmod 755 "$T/bin/$n"
done

sh "$T/apps/install-apps.sh" "$T/prefix" --app-dir "$T/appdir" --bin-dir "$T/bin" --no-icon-cache >"$T/out" 2>&1
rc=$?
if [ "$rc" -ne 0 ]; then
    echo "FAIL - install-apps.sh exited $rc"
    cat "$T/out"
    exit 1
fi

# the extra app is installed along with the current eleven
for n in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-projects taos-task taos-store taos-survival taos-setup taos-extra; do
    if [ -x "$T/appdir/bin/$n" ] && [ -x "$T/prefix/bin/$n" ]; then
        ok "$n installed"
    else
        bad "$n not installed"
    fi
done

# the extra desktop file was installed
if [ -f "$T/prefix/share/applications/my.taos.extra.desktop" ]; then
    ok "extra desktop file installed"
else
    bad "extra desktop file not installed"
fi

exit $fail
