#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# install-desktop.sh: install the native taOS desktop (shell pieces, apps, themes and the KWin session files)
# from build directories. Run by root. Idempotent. Staged: everything is checked in a temporary copy first and
# nothing on the system is touched until the checks pass. It never restarts or reloads anything; restart the
# session pieces afterwards with native/restart-desktop-pieces.sh (as the logged-in user).
#
#   install-desktop.sh --shell-build DIR --apps-build DIR [--apps-build DIR]... [--root DIR] [--check-only]
#
#   --shell-build DIR   the native/shell build directory (bar, dock, window, display, theme, launcher, search,
#                       notifyd, appgroups; overview and frame when built)
#   --apps-build DIR    a build directory with taos-* apps in it (repeatable: apps, settings, activity). A
#                       directory name may contain spaces.
#   --apps-lib DIR      a directory of private shared libraries for the apps (libzim and libxapian for Survival Studio);
#                       its lib*.so* files are copied to /opt/taos/apps/lib (repeatable, optional)
#   --root DIR          install into DIR instead of / (a fake root for testing). Without it the script must run as root.
#   --check-only        run the checks and stage, install nothing
#   --without-notifyd   remove taos-notifyd from the session components. Without either flag an install keeps
#                       whatever the person chose: it stays in TAOS_SHELL_COMPONENTS if it is already there
#   --with-notifyd      also start taos-notifyd (the notification server) with the session. Off by default: it has no
#                       popup yet, so it would take the notification bus name and show the person nothing
#
# There is no compositor argument: the desktop runs on KWin, which the distribution provides. Before anything is
# installed the KWin component is checked statically (native/kwin/check-static.sh: its defaults parse, the key table
# has no duplicates, every granted program exists, every started piece is installed). TAOS_KWIN_CHECK names another
# check script (tests).
#
# What it installs (paths relative to the root):
#   /opt/taos/shell/bin/<piece>         the shell binaries and taos-shell-session, taos-window-session-hook
#   /usr/local/bin/<piece>              wrappers that source /etc/taos/shell.env and exec the real binary
#   /opt/taos/apps/bin + /usr/local/{bin,share}   the apps, through native/apps/install-apps.sh
#   /usr/share/taos/themes/<theme>/     the shipped themes
#   /opt/taos/kwin/                     the KWin session files, through native/kwin/install.sh (the same files the
#                                       taos-desktop-session package carries); the compiled wallpaper layer is left alone
#   /etc/taos/shell.env                 TAOS_SHELL_COMPONENTS="taos-bar taos-dock taos-launcher"
#                                       (add taos-notifyd with --with-notifyd; off by default until a popup exists)
# Backups, timestamped, next to what they back up: <dir>.bak-<stamp> for /opt/taos/shell/bin, /opt/taos/apps/bin and
# /opt/taos/kwin, and <file>.bak-<stamp> for the edited file. The last lines printed are the rollback command.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=""
shell_build=""
apps_builds=""   # one directory per line: a name with a space stays whole
apps_libs=""
check_only=0
with_notifyd=0   # 1 = add, 0 = leave as it is, -1 = remove
while [ $# -gt 0 ]; do
    case $1 in
        --root) root=${2:?}; shift 2 ;;
        --sway|--validate-with) echo "install-desktop: $1 is removed: the desktop runs on KWin, there is no compositor to name" >&2; exit 2 ;;
        --shell-build) shell_build=${2:?}; shift 2 ;;
        --apps-build) apps_builds="$apps_builds
${2:?}"; shift 2 ;;
        --apps-lib) apps_libs="$apps_libs
${2:?}"; shift 2 ;;
        --check-only) check_only=1; shift ;;
        --with-notifyd) with_notifyd=1; shift ;;
        --without-notifyd) with_notifyd=-1; shift ;;
        -h|--help) sed -n '2,38p' "$0"; exit 0 ;;
        *) echo "install-desktop: unknown option $1" >&2; exit 2 ;;
    esac
done
die() { echo "install-desktop: $*" >&2; exit 1; }
[ -d "$shell_build" ] || die "--shell-build DIR is required"
[ -n "$apps_builds" ] || die "--apps-build DIR is required"
while IFS= read -r d; do
    [ -z "$d" ] || [ -d "$d" ] || die "$d is not a directory"
done <<EOF
$apps_builds
EOF
if [ -z "$root" ] && [ "$(id -u)" -ne 0 ]; then die "run as root (or use --root DIR for a fake root)"; fi
if [ -n "$root" ]; then mkdir -p "$root"; root=$(cd "$root" && pwd); fi
shell_build=$(cd "$shell_build" && pwd)
stamp=$(date -u +%Y%m%d-%H%M%S)

R=$root
kwin_dir=$R/opt/taos/kwin
shell_env=$R/etc/taos/shell.env
shell_bin=$R/opt/taos/shell/bin
apps_dir=$R/opt/taos/apps
themes_dir=$R/usr/share/taos/themes
local_bin=$R/usr/local/bin
components="taos-bar taos-dock taos-launcher"
# an update must never undo a person's choice: taos-notifyd stays in the line when it is already there
if [ "$with_notifyd" -eq 0 ] && [ -r "$shell_env" ] &&
    grep -E '^[[:space:]]*(export[[:space:]]+)?TAOS_SHELL_COMPONENTS=' "$shell_env" | tail -n 1 | grep -Eq '[" ]taos-notifyd([" ]|$)'; then
    with_notifyd=1
fi
[ "$with_notifyd" -ne 1 ] || components="$components taos-notifyd"
pieces="taos-bar taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-notifyd taos-appgroups"
# Installed when the shell build has them: the Bluetooth command, the plugin host, and the overview and frame
# (sway-only pieces that no KWin session starts; they go with the sway code).
optional_pieces="taos-overview taos-frame taos-bluetooth taos-plugins"

stage=$(mktemp -d "${TMPDIR:-/tmp}/taos-install-stage.XXXXXX")
trap 'rm -rf "$stage"' EXIT

# ---------------------------------------------------------------- stage: binaries
find_exe() { # <dir> <name>: an executable file called <name> anywhere under <dir>, not in CMakeFiles
    find "$1" -type f -name "$2" -perm -u+x -not -path '*/CMakeFiles/*' 2>/dev/null | head -n 1
}
mkdir -p "$stage/bin"
for p in $pieces; do
    f=$(find_exe "$shell_build" "$p")
    [ -n "$f" ] || die "$p not found under $shell_build (build the shell first)"
    cp "$f" "$stage/bin/$p"
done
for p in $optional_pieces; do
    f=$(find_exe "$shell_build" "$p")
    [ -n "$f" ] || { echo "install-desktop: $p not built; skipped"; continue; }
    cp "$f" "$stage/bin/$p"
    pieces="$pieces $p"
done
cp "$here/shell/taos-shell-session" "$stage/bin/taos-shell-session"
cp "$here/shell/window/session/taos-window-session-hook" "$stage/bin/taos-window-session-hook"
chmod 0755 "$stage"/bin/*
for a in taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages taos-projects; do
    ok=0
    while IFS= read -r d; do
        [ -z "$d" ] || [ -z "$(find_exe "$d" "$a")" ] || ok=1
    done <<EOF
$apps_builds
EOF
    [ "$ok" -eq 1 ] || die "$a not found under: $(printf '%s' "$apps_builds" | tr '\n' ' ')"
done

# ---------------------------------------------------------------- 1. check the KWin component
kwin_check=${TAOS_KWIN_CHECK:-$here/kwin/check-static.sh}
[ -r "$kwin_check" ] || die "$kwin_check not found"
sh "$kwin_check" --root "${R:-/}" --installer "$here/install-desktop.sh" || die "the KWin component does not pass its static check; nothing was installed"
echo "ok: the KWin component passes its static check"
if [ "$check_only" -eq 1 ]; then echo "check only: nothing installed"; exit 0; fi

# ---------------------------------------------------------------- 2. backups
backup() { # <path>: copy a dir or file to <path>.bak-<stamp>; records it for the rollback
    [ -e "$1" ] || { echo "absent $1" >>"$stage/backups"; return 0; }
    cp -a "$1" "$1.bak-$stamp"
    echo "saved $1" >>"$stage/backups"
}
: >"$stage/backups"
mkdir -p "$R/etc/taos" "$R/opt/taos"
backup "$shell_bin"
backup "$apps_dir/bin"
backup "$kwin_dir"
backup "$shell_env"

# ---------------------------------------------------------------- 3. install
changes="$stage/changes"
: >"$changes"
put() { # <src> <dest> <mode>: copy beside, then rename, so a running copy keeps working
    mkdir -p "$(dirname "$2")"
    if [ ! -e "$2" ]; then echo "new $2" >>"$changes"; elif ! cmp -s "$1" "$2"; then echo "changed $2" >>"$changes"; fi
    cp "$1" "$2.new"
    chmod "$3" "$2.new"
    mv -f "$2.new" "$2"
}
mkdir -p "$shell_bin" "$local_bin"
for f in "$stage"/bin/*; do
    n=$(basename "$f")
    put "$f" "$shell_bin/$n" 0755
    # a wrapper: the Qt prefix and plugin paths come from shell.env, like the apps' wrappers
    sed -e "s|@NAME@|$n|g" -e "s|@APP_DIR@|/opt/taos/shell|g" "$here/apps/packaging/app-wrapper.in" >"$stage/wrapper"
    put "$stage/wrapper" "$local_bin/$n" 0755
done
echo "installed shell binaries to $shell_bin, wrappers to $local_bin"

( cd "$apps_dir/bin" 2>/dev/null && md5sum -- * 2>/dev/null ) >"$stage/apps-before" || true
# one argument per directory, so a name with a space in it stays whole
set -- "$R/usr/local" --app-dir "$apps_dir" --runtime-app-dir /opt/taos/apps --no-icon-cache
while IFS= read -r d; do [ -z "$d" ] || set -- "$@" --bin-dir "$d"; done <<EOF
$apps_builds
EOF
while IFS= read -r d; do [ -z "$d" ] || set -- "$@" --lib-dir "$d"; done <<EOF
$apps_libs
EOF
sh "$here/apps/install-apps.sh" "$@"

( cd "$apps_dir/bin" 2>/dev/null && md5sum -- * 2>/dev/null ) >"$stage/apps-after" || true
mkdir -p "$themes_dir"
for t in "$here"/shell/common/resources/themes/*/; do
    n=$(basename "$t")
    mkdir -p "$themes_dir/$n"
    if [ ! -e "$themes_dir/$n/theme.json" ]; then echo "new $themes_dir/$n/theme.json" >>"$changes"
    elif ! cmp -s "$t"theme.json "$themes_dir/$n/theme.json"; then echo "changed $themes_dir/$n/theme.json" >>"$changes"; fi
    cp "$t"theme.json "$themes_dir/$n/theme.json.new"
    mv -f "$themes_dir/$n/theme.json.new" "$themes_dir/$n/theme.json"
done
# themes that ship as folders (Workbench, Parallax): the whole folder, wallpapers and fonts included, replaced file by file
for t in "$here"/shell/themes/*/; do
    [ -f "$t"theme.json ] || continue
    n=$(basename "$t")
    mkdir -p "$themes_dir/$n"
    (cd "$t" && find . -type f) | while IFS= read -r f; do
        mkdir -p "$themes_dir/$n/$(dirname "$f")"
        if [ ! -e "$themes_dir/$n/$f" ]; then echo "new $themes_dir/$n/$f" >>"$changes"
        elif ! cmp -s "$t$f" "$themes_dir/$n/$f"; then echo "changed $themes_dir/$n/$f" >>"$changes"; fi
        cp "$t$f" "$themes_dir/$n/$f.new"
        mv -f "$themes_dir/$n/$f.new" "$themes_dir/$n/$f"
    done
done
echo "installed themes to $themes_dir"
# Plugin packages the Store offers (never installed for everyone: a person installs one for themselves).
plugin_pkgs=$R/usr/share/taos/plugin-packages
built_pkgs=$(find "$shell_build" -maxdepth 2 -type d -name plugin-packages -not -path '*/CMakeFiles/*' 2>/dev/null | head -n 1)
if [ -n "$built_pkgs" ]; then
    mkdir -p "$plugin_pkgs"
    for p in "$built_pkgs"/*/; do
        [ -f "$p"manifest.json ] || continue
        n=$(basename "$p")
        rm -rf "$plugin_pkgs/$n.new"
        cp -Rp "$p" "$plugin_pkgs/$n.new"
        rm -rf "$plugin_pkgs/$n"
        mv "$plugin_pkgs/$n.new" "$plugin_pkgs/$n"
        echo "offered plugin package $n in $plugin_pkgs"
    done
fi
# Fonts a theme bundles (themes/<id>/fonts/*.ttf): fontconfig must know them so the compositor's title bars (pango) can use
# them too. One drop-in names the theme folder; no font is copied anywhere else.
fc_dir=$R/etc/fonts/conf.d
mkdir -p "$fc_dir"
cat >"$stage/fc.conf" <<'FC'
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<!-- Installed by native/install-desktop.sh: the fonts the taOS themes bundle (usr/share/taos/themes/<id>/fonts). -->
<fontconfig>
  <dir>/usr/share/taos/themes</dir>
</fontconfig>
FC
put "$stage/fc.conf" "$fc_dir/60-taos-theme-fonts.conf" 0644
# JetBrainsMono Nerd Font is the default monospace for taOS terminals (foot today, taOSterm later):
# fontconfig prepends it to monospace family requests, so any terminal shows Nerd glyphs, and falls
# back through it (and then the rest of the stack) for glyphs it lacks.
cat >"$stage/fc.conf" <<'FC'
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<!-- Installed by native/install-desktop.sh: JetBrainsMono Nerd Font (bundled by the parallax theme,
     OFL 1.1, fonts/OFL-JetBrainsMonoNerdFont.txt) is the default monospace for taOS terminals, with
     fontconfig fallback so any terminal gets the Nerd glyphs. -->
<fontconfig>
  <match target="pattern">
    <test name="family"><string>monospace</string></test>
    <edit name="family" mode="prepend" binding="strong"><string>JetBrainsMono Nerd Font</string></edit>
  </match>
</fontconfig>
FC
put "$stage/fc.conf" "$fc_dir/61-taos-nerd-monospace.conf" 0644
if [ -z "$root" ] && command -v fc-cache >/dev/null 2>&1; then
    fc-cache -s "$themes_dir" 2>/dev/null && echo "fontconfig cache refreshed for $themes_dir"
fi

# the KWin session files: the same install.sh the package uses; files written beside, then renamed into place
( cd "$kwin_dir" 2>/dev/null && find . -type f -o -type l | sort | xargs -r -d '\n' md5sum -- 2>/dev/null ) >"$stage/kwin-before" || true
sh "$here/kwin/install.sh" --destdir "$R" >/dev/null || die "native/kwin/install.sh failed"
( cd "$kwin_dir" 2>/dev/null && find . -type f -o -type l | sort | xargs -r -d '\n' md5sum -- 2>/dev/null ) >"$stage/kwin-after" || true
echo "installed the KWin session files to $kwin_dir"

mkdir -p "$(dirname "$shell_env")"
touch "$shell_env"
if grep -Eq '^[[:space:]]*(export[[:space:]]+)?TAOS_SHELL_COMPONENTS=' "$shell_env"; then
    sed -E "s|^([[:space:]]*(export[[:space:]]+)?)TAOS_SHELL_COMPONENTS=.*\$|\\1TAOS_SHELL_COMPONENTS=\"$components\"|" "$shell_env" >"$stage/shell.env"
else
    { cat "$shell_env"; echo "TAOS_SHELL_COMPONENTS=\"$components\""; } >"$stage/shell.env"
fi
put "$stage/shell.env" "$shell_env" 0644

# The install owner's Linux account is linked to their taOS person automatically (the controller reads this
# root-owned file; see the desktop sign-in socket). Written once, never overwritten, so an update on an
# existing install links the owner without anyone running a command and never undoes a later change.
owner_file=$R/etc/taos/owner-linux-user
if [ ! -e "$owner_file" ]; then
    owner=${TAOS_OWNER_USER:-${SUDO_USER:-}}
    if [ -n "$owner" ] && [ "$owner" != root ] && id "$owner" >/dev/null 2>&1; then
        printf '%s\n' "$owner" >"$stage/owner-linux-user"
        put "$stage/owner-linux-user" "$owner_file" 0644
        echo "linked the Linux account '$owner' to this install's owner ($owner_file)"
    else
        echo "note: the install owner's Linux account is not known (set TAOS_OWNER_USER); the desktop will ask for a taOS sign-in until it is linked"
    fi
fi
echo "TAOS_SHELL_COMPONENTS=\"$components\" in $shell_env"

# ---------------------------------------------------------------- 3b. what applies how
apps_changed=$(diff "$stage/apps-before" "$stage/apps-after" 2>/dev/null | sed -n 's/^> [0-9a-f]*  *//p' | tr '\n' ' ')
bins_changed=$(sed -n "s#^\(changed\|new\) $shell_bin/##p" "$changes" | grep -v '\.new$' | tr '\n' ' ')
kwin_changed=$(diff "$stage/kwin-before" "$stage/kwin-after" 2>/dev/null | sed -n 's/^> [0-9a-f]*  *\.\///p' | tr '\n' ' ')
data_changed=$(grep -c " $themes_dir/\| $fc_dir/" "$changes" || true)
echo
echo "=== what this changed, and what it needs ==="
echo "Running processes keep what they started with. Nothing was restarted or reloaded."
if [ -n "$kwin_changed" ]; then
    echo "KWIN SESSION FILES changed: $kwin_changed"
    echo "  A changed window bridge or key table is picked up by restart-desktop-pieces.sh (it restarts the bridge, which reloads its script);"
    echo "  a changed title bar or defaults file by restart-desktop-pieces.sh --reload (KWin reconfigure, safe in a running session)."
    echo "  KWin itself and the session script apply at the next sign-in: KWin is never restarted for the person."
else
    echo "KWin session files: unchanged"
fi
pieces_restart=""
for c in $components; do case " $bins_changed " in *" $c "*) pieces_restart="$pieces_restart $c";; esac; done
if [ -n "$pieces_restart" ]; then
    echo "SHELL PIECES RESTART needed (restart-desktop-pieces.sh, as the logged-in user; no window is closed):"
    echo "  changed:$pieces_restart"
else
    echo "shell pieces restart: not needed (no bar, dock or launcher binary changed)"
fi
case " $bins_changed " in *" taos-window "*) echo "taos-window changed: the running mode daemon keeps the old binary until the session is restarted (restart-desktop-pieces.sh never restarts it).";; esac
case " $bins_changed " in *" taos-window-session-hook "*) echo "taos-window-session-hook changed: the running watcher keeps the old copy; stop it by its pid (it is a sh script named taos-window-session-hook) and start the new one, or log out and in. The new copy is single-instance and exits when its compositor socket is gone.";; esac
case " $bins_changed " in *" taos-theme "*|*" taos-appgroups "*|*" taos-display "*|*" taos-search "*) echo "command line tools changed (${bins_changed}): used by the next command, nothing to restart.";; esac
if [ -n "$apps_changed" ]; then
    echo "APPS changed: $apps_changed"
    echo "  open copies keep running the old binary. Close them and open them again."
    echo "  The new apps keep their single-instance socket in \$XDG_RUNTIME_DIR/taos (the old ones used /tmp): while an OLD copy is"
    echo "  still open, starting the app again opens a SECOND copy instead of raising the first. Close old windows first."
fi
if [ "$data_changed" -gt 0 ]; then
    echo "themes, wallpapers and fonts: $data_changed file(s) changed. No restart: the theme list is read when a theme is chosen."
    echo "  Bundled fonts reach the title bars through fontconfig; they show after the next KWin reconfigure or sign-in."
fi
echo "============================================="

# ---------------------------------------------------------------- 4. rollback
rb=$R/opt/taos/desktop-rollback-$stamp.sh
{
    echo '#!/bin/sh'
    echo "# Undo install-desktop.sh ($stamp): put the backed-up directories and files back."
    echo "# The current ones are kept as <name>.rolledback-$stamp. Nothing is restarted."
    echo 'set -eu'
    while read -r kind path; do
        if [ "$kind" = saved ]; then
            echo "[ ! -e '$path' ] || mv '$path' '$path.rolledback-$stamp'"
            echo "cp -a '$path.bak-$stamp' '$path'"
        else
            echo "[ ! -e '$path' ] || mv '$path' '$path.rolledback-$stamp'"
        fi
    done <"$stage/backups"
    echo "echo 'rolled back. Run restart-desktop-pieces.sh to start the old pieces.'"
} >"$rb"
chmod 0755 "$rb"
echo
echo "Nothing was restarted or reloaded. To use the new pieces, as the logged-in user:"
echo "  sh $here/restart-desktop-pieces.sh [--reload]"
echo "Rollback:"
echo "  sh $rb"
