#!/bin/bash
# Rebuild the TinyAgentOS desktop SPA when the source is newer than the bundle.
#
# Launched by tinyagentos-rebuild-desktop.service AFTER the controller is already
# running, so a stale (or missing) bundle never blocks service startup.  Previously
# this was an ExecStartPre in tinyagentos.service, which added ~50 s to every
# restart after a git pull, and the mtime check could fire spuriously after a
# checkout/rebase even when nothing changed (taOS #807).
#
# The script is designed to be run from the install directory (WorkingDirectory=),
# matching the paths the old ExecStartPre used.

set -euo pipefail

# The service unit sets WorkingDirectory to the install root, so relative
# paths resolve correctly without needing a parameter.
if [ ! -d desktop ]; then
    echo "[taos-rebuild-desktop] no desktop/ directory found — nothing to rebuild"
    exit 0
fi

# Check whether any desktop build source is newer than the bundle.
# The bundle is considered stale if ANY of these are newer than
# static/desktop/index.html:
#   • desktop/src/**           — the React/TypeScript source
#   • desktop/package.json     — dependency declarations
#   • desktop/*-lock.*         — dependency lock-files (package-lock.json, pnpm-lock.yaml, etc.)
#   • desktop/vite.config.*    — Vite build config
#   • desktop/tsconfig*.json   — TypeScript compiler config
#
# Using -print -quit so find stops at the first hit (no need to scan everything).
_stale_src=""
_stale_cfg=""
_dirty_inputs=""
if [ -f static/desktop/index.html ]; then
    # Provenance check: if a fetched bundle matches current source, skip
    # regardless of filesystem mtimes (which can be misleading after a fetch).
    # Only trust provenance when the desktop/ working tree is clean (matches
    # the committed HEAD:desktop) -- otherwise local edits or untracked build
    # inputs could be skipped by a stale-but-matching marker.
    #
    # A failing `git status` (git missing, broken/absent .git, unreadable index,
    # extracted tarball) is treated as DIRTY, not clean: we cannot prove the tree
    # matches HEAD, so we rebuild rather than serve a bundle we cannot vouch for.
    # This matches _is_desktop_working_tree_clean() in tinyagentos/desktop_rebuild.py,
    # which returns False on a non-zero git exit.
    _provenance_file="static/desktop/.taos-bundle-provenance"
    _tree_verified=1
    _working_tree_status="$(git status --porcelain --untracked-files=normal -- desktop 2>/dev/null)" || _tree_verified=0
    if [ "$_tree_verified" = 1 ] && [ -z "$_working_tree_status" ] && [ -f "$_provenance_file" ]; then
        _current_tree="$(git rev-parse HEAD:desktop 2>/dev/null || echo "")"
        _recorded_tree="$(cat "$_provenance_file" 2>/dev/null || echo "")"
        if [ -n "$_current_tree" ] && [ "$_current_tree" = "$_recorded_tree" ]; then
            echo "[taos-rebuild-desktop] desktop bundle provenance is current, skipping rebuild"
            exit 0
        fi
    fi

    # Dirty build inputs outrank the mtime heuristic. A modified or untracked
    # src file / package.json / lock-file / vite or tsconfig can easily be OLDER
    # than the bundle -- restored from an archive or backup that preserved
    # mtimes, or written on a clock-skewed host (a Pi with no RTC) -- and the
    # mtime scan would then report "current" for a bundle that was never built
    # from it.  Only git-VERIFIED dirt counts: a git-less tarball install would
    # otherwise run a full npm rebuild on every service start, the exact cost
    # this check exists to avoid, so those hosts keep the mtime heuristic that
    # predates the provenance marker.  Mirrors _dirty_desktop_build_inputs() in
    # tinyagentos/desktop_rebuild.py.
    if [ "$_tree_verified" = 1 ] && [ -n "$_working_tree_status" ]; then
        _dirty_inputs="$(printf '%s\n' "$_working_tree_status" \
            | sed -e 's/^...//' -e 's/.* -> //' \
            | grep -vE '(^|/)node_modules/' \
            | grep -E '^"?desktop/(src/|package\.json|[^/]*-lock\.|vite\.config\.|tsconfig[^/]*\.json)' || true)"
    fi

    _stale_src="$(find desktop/src -type f -not -path '*/node_modules/*' -newer static/desktop/index.html -print -quit 2>/dev/null)"
    # node_modules is a build OUTPUT of the lock-file, and npm rewrites thousands
    # of package.json files in there on every install -- scanning it here made an
    # install alone (with no source change) look like a stale bundle.
    _stale_cfg="$(find desktop -path 'desktop/node_modules' -prune -o \( -name 'package.json' -o -name '*-lock.*' -o -name 'vite.config.*' -o -name 'tsconfig*.json' \) -type f -newer static/desktop/index.html -print -quit 2>/dev/null)"
    if [ -z "$_stale_src" ] && [ -z "$_stale_cfg" ] && [ -z "$_dirty_inputs" ]; then
        echo "[taos-rebuild-desktop] desktop bundle is current — skipping rebuild"
        exit 0
    fi
fi

if [ -n "$_dirty_inputs" ] && [ -z "$_stale_src" ] && [ -z "$_stale_cfg" ]; then
    echo "[taos-rebuild-desktop] desktop build inputs are modified but not newer than the bundle — rebuilding..."
else
    echo "[taos-rebuild-desktop] desktop source newer than bundle (or no bundle) — rebuilding..."
fi

# Guard: without package.json, npm install will fail with a confusing error.
# Exit cleanly so the service doesn't look broken when this is a bare install
# that hasn't checked out the desktop subdirectory yet.
if [ ! -f desktop/package.json ]; then
    echo "[taos-rebuild-desktop] desktop/package.json not found — skipping rebuild (desktop source not checked out?)"
    exit 0
fi

# Dependencies: install only when node_modules is missing or package-lock.json
# changed since the last install. `npm ci` installs exactly from the committed
# lockfile and never rewrites it. `npm install` did rewrite
# desktop/package-lock.json (npm 10 strips fields a newer npm wrote), leaving
# the tree dirty and making this service rebuild the SPA on every start.
# Mirrors _deps_install_needed() in tinyagentos/desktop_rebuild.py.
_lock_hash() {
    if [ -f desktop/package-lock.json ]; then
        if command -v sha256sum >/dev/null 2>&1; then
            sha256sum desktop/package-lock.json | awk '{print $1}'
        elif command -v shasum >/dev/null 2>&1; then
            shasum -a 256 desktop/package-lock.json | awk '{print $1}'
        fi
    fi
}

_stage=""
trap 'rm -rf "${_stage:-}"' EXIT

_deps_needed=1
if [ -d desktop/node_modules ]; then
    _cur_lock_hash="$(_lock_hash || true)"
    if [ -n "$_cur_lock_hash" ] \
        && [ "$(cat desktop/node_modules/.taos-deps-lock 2>/dev/null || true)" = "$_cur_lock_hash" ]; then
        _deps_needed=0
    fi
fi

_build_ok=1
if [ "$_deps_needed" = 1 ]; then
    if ! (cd desktop && npm ci --silent); then
        echo "[taos-rebuild-desktop] npm ci failed; falling back to npm install" >&2
        if ! (cd desktop && npm install --silent); then
            _build_ok=0
        else
            # Discard any lockfile rewrite so the tree stays clean for the
            # next git-pull update (double-covered by apply_update()).
            if ! (cd desktop && git checkout -- package-lock.json >/dev/null 2>&1); then
                echo "[taos-rebuild-desktop] warning: could not restore desktop/package-lock.json after npm install" >&2
            fi
        fi
    fi
    if [ "$_build_ok" = 1 ]; then
        _cur_lock_hash="$(_lock_hash || true)"
        if [ -n "$_cur_lock_hash" ] && [ -d desktop/node_modules ]; then
            printf '%s' "$_cur_lock_hash" > desktop/node_modules/.taos-deps-lock 2>/dev/null || true
        fi
    fi
else
    echo "[taos-rebuild-desktop] dependencies unchanged — skipping install"
fi

if [ "$_build_ok" = 1 ]; then
    # Build into a staging directory on the same filesystem and swap it into
    # place afterwards. Building directly into static/desktop emptied the live
    # directory for the length of the vite build, so every rebuild served a 404
    # on /desktop until it finished.
    mkdir -p static 2>/dev/null || true
    if _stage="$(mktemp -d "static/.desktop-build-$$.XXXXXX" 2>/dev/null)"; then
        _stage_abs="$(cd "$_stage" && pwd)"
        if ! (cd desktop && npm run build -- --outDir "$_stage_abs"); then
            _build_ok=0
        elif [ ! -f "$_stage/index.html" ]; then
            echo "[taos-rebuild-desktop] build produced no index.html in staging — keeping the existing bundle" >&2
            _build_ok=0
        fi
        if [ "$_build_ok" = 1 ]; then
            _trash="static/desktop.trash-$$"
            rm -rf "$_trash"
            if [ -d static/desktop ] && ! mv static/desktop "$_trash"; then
                echo "[taos-rebuild-desktop] could not move the live bundle aside — keeping it" >&2
                _build_ok=0
            elif [ "$_build_ok" = 1 ]; then
                if ! mv "$_stage" static/desktop; then
                    [ -d "$_trash" ] && mv "$_trash" static/desktop 2>/dev/null || true
                    echo "[taos-rebuild-desktop] could not install the staged bundle — restored the previous bundle" >&2
                    _build_ok=0
                else
                    _stage=""
                    rm -rf "$_trash"
                fi
            fi
        fi
        if [ -n "$_stage" ]; then
            rm -rf "$_stage"
            _stage=""
        fi
    else
        echo "[taos-rebuild-desktop] could not create a staging directory under static/ — building in place" >&2
        (cd desktop && npm run build) || _build_ok=0
    fi
fi

if [ "$_build_ok" = 1 ]; then
    echo "[taos-rebuild-desktop] desktop rebuild succeeded"
    # The marker names HEAD:desktop, so it only describes what we just built
    # when the tree that was built is clean.  After a build from a dirty tree we
    # invalidate any existing marker instead of recording a SHA the bundle does
    # not correspond to -- otherwise reverting the edits would present a clean
    # tree plus a matching marker in front of a bundle built from edited source.
    # Mirrors rebuild_desktop_bundle_if_stale() in tinyagentos/desktop_rebuild.py.
    _current_tree="$(git rev-parse HEAD:desktop 2>/dev/null || echo "")"
    if ! _post_build_status="$(git status --porcelain --untracked-files=normal -- desktop 2>/dev/null)" \
        || [ -n "$_post_build_status" ]; then
        rm -f static/desktop/.taos-bundle-provenance || true
        echo "[taos-rebuild-desktop] desktop tree is dirty (or git unavailable) -- provenance marker cleared"
    elif [ -n "$_current_tree" ]; then
        mkdir -p static/desktop || { echo "[taos-rebuild-desktop] could not create static/desktop -- bundle provenance marker NOT written; next update may fall through to the mtime path" >&2; exit 0; }
        # Per-invocation scratch file: two rebuilds racing (systemd Restart=, or a
        # manual `systemctl start` over an in-flight run) must not read or delete
        # each other's stderr capture and swallow a real write failure.
        _marker_err="$(mktemp "${TMPDIR:-/tmp}/taos-rebuild-desktop-marker.XXXXXX")"
        if ! echo "$_current_tree" > static/desktop/.taos-bundle-provenance 2>"$_marker_err"; then
            echo "[taos-rebuild-desktop] could not write bundle provenance marker: $(cat "$_marker_err")" >&2
            rm -f "$_marker_err"
            exit 0
        fi
        rm -f "$_marker_err"
    else
        # git status succeeded and reported a clean tree, but rev-parse could
        # not resolve HEAD:desktop (unborn HEAD, or a shallow/partial checkout
        # missing the tree object). We cannot vouch for what was just built,
        # so an existing marker must not survive unverified. Mirrors the
        # Python path's `if tree_sha and clean: record else: clear`.
        rm -f static/desktop/.taos-bundle-provenance || true
        echo "[taos-rebuild-desktop] could not resolve HEAD:desktop -- provenance marker cleared"
    fi
elif [ -f static/desktop/index.html ]; then
    echo "[taos-rebuild-desktop] desktop rebuild FAILED -- keeping the existing bundle (see journalctl -u tinyagentos-rebuild-desktop)"
else
    echo "[taos-rebuild-desktop] desktop rebuild FAILED and no existing bundle — UI may be unavailable until a successful rebuild"
    exit 1
fi
