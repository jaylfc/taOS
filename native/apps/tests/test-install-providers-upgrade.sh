#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Upgrading over an install that had the separate Providers app: one launcher entry afterwards, and nothing of the
# old app left behind once Models has taken its place. Without taos-models the old app stays as it was.
# Usage: test-install-providers-upgrade.sh <install-apps.sh>
set -u
INSTALL=${1:?path to install-apps.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/taos-providers-upgrade.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
fail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }

old_install() { # <root>: what the separate Providers app left behind
    mkdir -p "$1/prefix/bin" "$1/prefix/share/applications" "$1/appdir/bin" "$1/new"
    printf '[Desktop Entry]\nType=Application\nName=Providers\nExec=taos-providers %%U\n' \
        >"$1/prefix/share/applications/my.taos.providers.desktop"
    for f in "$1/prefix/bin/taos-providers" "$1/appdir/bin/taos-providers"; do
        printf '#!/bin/sh\necho old-providers\n' >"$f"
        chmod 755 "$f"
    done
}
binary() { printf '#!/bin/sh\necho "%s $*"\n' "$2" >"$1/$2"; chmod 755 "$1/$2"; }
upgrade() { # <root>
    sh "$INSTALL" "$1/prefix" --app-dir "$1/appdir" --bin-dir "$1/new" --no-icon-cache >"$1/out" 2>&1 \
        || { bad "install-apps.sh failed"; cat "$1/out"; }
}
entries() { # <root>: the launcher entries of Providers and Models that are shown
    for f in "$1"/prefix/share/applications/my.taos.providers.desktop "$1"/prefix/share/applications/my.taos.models.desktop; do
        [ -f "$f" ] && ! grep -q '^NoDisplay=true' "$f" && basename "$f" .desktop
    done
    true
}

A="$T/with-models"; old_install "$A"; binary "$A/new" taos-models; upgrade "$A"
[ "$(entries "$A")" = my.taos.models ] && ok "one launcher entry: Models" || bad "launcher entries: $(entries "$A" | tr '\n' ' ')"
case $("$A/prefix/bin/taos-providers" --provider x 2>&1) in
    "taos-models --page cloud --provider x") ok "taos-providers opens Models" ;;
    *) bad "taos-providers does not open Models" ;;
esac
[ ! -e "$A/appdir/bin/taos-providers" ] && ok "the old Providers program is gone" || bad "the old Providers program is left behind"

B="$T/without-models"; old_install "$B"; binary "$B/new" taos-dashboard; upgrade "$B"
[ "$(entries "$B")" = my.taos.providers ] && ok "no Models: one launcher entry, Providers" || bad "launcher entries: $(entries "$B" | tr '\n' ' ')"
[ "$("$B/prefix/bin/taos-providers")" = old-providers ] && [ -x "$B/appdir/bin/taos-providers" ] \
    && ok "no Models: the old Providers still runs" || bad "the old Providers was taken away with nothing in its place"

exit $fail
