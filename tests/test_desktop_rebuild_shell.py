"""Shell tests for scripts/rebuild-desktop.sh (the systemd rebuild path).

Covers provenance, staging/atomic swap and dependency-install behaviour of
the rebuild script so it matches tinyagentos/desktop_rebuild.py.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# scripts/rebuild-desktop.sh -- the systemd path must match the Python gate
# ---------------------------------------------------------------------------


REBUILD_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "rebuild-desktop.sh"


def _git_shim(bin_dir, *, status_rc, status_out="", tree_sha="TREE_SHA"):
    """Install a fake `git` on PATH with per-subcommand exit code and output."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim = bin_dir / "git"
    shim.write_text(
        "#!/bin/bash\n"
        "if [ -n \"${GIT_CALLS_FILE:-}\" ]; then echo \"$*\" >> \"$GIT_CALLS_FILE\"; fi\n"
        "for a in \"$@\"; do\n"
        "  case \"$a\" in\n"
        f"    status) printf '%s' {shlex.quote(status_out)}; exit {status_rc} ;;\n"
        f"    rev-parse) echo {tree_sha}; exit 0 ;;\n"
        "  esac\n"
        "done\n"
        "exit 0\n"
    )
    shim.chmod(0o755)
    return shim


_NPM_SHIM_TEMPLATE = """#!/bin/bash
if [ -n "${NPM_CALLS_FILE:-}" ]; then echo "$*" >> "$NPM_CALLS_FILE"; fi
case "$1" in
  ci) exit %(ci_rc)d ;;
  install) exit %(install_rc)d ;;
  run)
    out=""
    prev=""
    for a in "$@"; do
      if [ "$prev" = "--outDir" ]; then out="$a"; fi
      prev="$a"
    done
    if [ "%(build_rc)d" != "0" ]; then exit %(build_rc)d; fi
    if [ -n "$out" ]; then
      if [ -n "${LIVE_BUNDLE_FILE:-}" ] && [ -n "${LIVE_SNAPSHOT_FILE:-}" ] && [ -f "$LIVE_BUNDLE_FILE" ]; then
        cp "$LIVE_BUNDLE_FILE" "$LIVE_SNAPSHOT_FILE"
      fi
      mkdir -p "$out"
      printf '%%s' %(build_html)s > "$out/index.html"
      %(marker_dir)s
    fi
    exit 0 ;;
esac
exit 0
"""


def _npm_shim(bin_dir, *, ci_rc=0, install_rc=0, build_rc=0,
              build_html="<html>rebuilt</html>", marker_dir=False):
    """Fake npm for the shell rebuild script.

    `npm ci`/`npm install` exit with the configured status; `npm run build --
    --outDir DIR` writes index.html (and optionally a directory at the
    provenance-marker path) into DIR, like vite would.
    """
    bin_dir.mkdir(parents=True, exist_ok=True)
    npm = bin_dir / "npm"
    npm.write_text(_NPM_SHIM_TEMPLATE % {
        "ci_rc": ci_rc,
        "install_rc": install_rc,
        "build_rc": build_rc,
        "build_html": shlex.quote(build_html),
        "marker_dir": 'mkdir -p "$out/.taos-bundle-provenance"' if marker_dir else ":",
    })
    npm.chmod(0o755)
    return npm


def _run_rebuild_script(cwd, bin_dir, extra_env=None):
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(REBUILD_SCRIPT)],
        cwd=str(cwd), env=env, capture_output=True, text=True, timeout=60,
    )


def test_script_treats_failing_git_status_as_dirty(tmp_path):
    """`git status` failing must NOT be read as a clean tree.

    The old `|| echo ""` swallowed the exit code, so a missing git, a broken
    .git, or an unreadable index produced an empty status string that read as
    "clean" and let the script trust the provenance marker -- serving a stale
    bundle from the systemd path while the Python gate correctly rebuilt.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<html />")
    # Marker matches what the (working) rev-parse reports.
    (static_dir / ".taos-bundle-provenance").write_text("TREE_SHA\n")
    # Source newer than bundle so the mtime fallback also says "rebuild".
    os.utime(static_dir / "index.html", (time.time() - 60, time.time() - 60))
    os.utime(src_dir / "App.tsx", (time.time(), time.time()))
    # No desktop/package.json -> the script stops right after deciding to rebuild.
    _git_shim(tmp_path / "bin", status_rc=1)

    proc = _run_rebuild_script(tmp_path, tmp_path / "bin")
    assert proc.returncode == 0, proc.stderr
    assert "provenance is current" not in proc.stdout, proc.stdout
    assert "newer than bundle" in proc.stdout, proc.stdout


def test_script_skips_rebuild_when_git_status_is_clean_and_marker_matches(tmp_path):
    """Control for the test above: a working, clean `git status` still skips."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<html />")
    (static_dir / ".taos-bundle-provenance").write_text("TREE_SHA\n")
    os.utime(static_dir / "index.html", (time.time() - 60, time.time() - 60))
    os.utime(src_dir / "App.tsx", (time.time(), time.time()))
    _git_shim(tmp_path / "bin", status_rc=0)

    proc = _run_rebuild_script(tmp_path, tmp_path / "bin")
    assert proc.returncode == 0, proc.stderr
    assert "provenance is current" in proc.stdout, proc.stdout


def test_script_reports_provenance_marker_write_failure(tmp_path):
    """The post-build marker write uses a private scratch file for stderr.

    Concurrent invocations used to share /tmp/.taos-rebuild-desktop-marker.err,
    so one run's `rm -f` could delete another's in-flight error text and swallow
    a real write failure.  This pins that the failure is still reported.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    # No index.html -> unconditional rebuild; the fake build emits a directory
    # at the marker path so the post-build redirect fails and the script must
    # say so on stderr and still exit 0.
    (static_dir / ".taos-bundle-provenance").mkdir()
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir, marker_dir=True)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert "could not write bundle provenance marker" in proc.stderr, proc.stderr


def test_script_clears_provenance_marker_after_a_dirty_build(tmp_path):
    """A build from a dirty desktop/ tree must not leave a HEAD-shaped marker.

    `git rev-parse HEAD:desktop` reports the committed tree, never the local
    edits the build consumed, so recording it here would let a later revert
    present a clean tree plus a matching marker in front of a bundle built from
    the edited source.  Mirrors the Python path's behaviour.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// local edit")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    marker = static_dir / ".taos-bundle-provenance"
    marker.write_text("TREE_SHA\n")
    # No index.html -> unconditional rebuild.
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0, status_out=" M desktop/src/App.tsx\n")
    _npm_shim(bin_dir)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert not marker.exists(), proc.stdout
    assert "provenance marker cleared" in proc.stdout, proc.stdout


def test_script_clears_stale_marker_when_rev_parse_fails_on_a_clean_tree(tmp_path):
    """A clean tree that git cannot resolve must not leave a stale marker.

    `git status` can succeed and report clean while `git rev-parse
    HEAD:desktop` fails (unborn HEAD, or a shallow/partial checkout missing
    the tree object). `_current_tree` is then empty and, before this fix,
    neither the dirty-tree branch nor the `[ -n "$_current_tree" ]` branch
    ran -- an existing marker from a previous build survived unchanged even
    though it was never re-verified against this build. Mirrors the Python
    path's `if tree_sha and clean: record else: clear`.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    marker = static_dir / ".taos-bundle-provenance"
    marker.write_text("STALE_SHA\n")
    # No index.html -> unconditional rebuild.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim = bin_dir / "git"
    shim.write_text(
        "#!/bin/bash\n"
        "for a in \"$@\"; do\n"
        "  case \"$a\" in\n"
        "    status) printf ''; exit 0 ;;\n"
        "    rev-parse) exit 128 ;;\n"
        "  esac\n"
        "done\n"
        "exit 0\n"
    )
    shim.chmod(0o755)
    _npm_shim(bin_dir)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert not marker.exists(), proc.stdout
    assert "provenance marker cleared" in proc.stdout, proc.stdout


def test_script_stages_build_and_leaves_live_bundle_untouched_during_build(tmp_path):
    """The systemd path must not empty static/desktop while vite is building.

    Building in place served 404 on /desktop for the whole build. The shell
    script builds into its own staging directory and swaps it in afterwards.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old_asset = static_dir / "assets" / "index-OLD.js"
    old_asset.parent.mkdir()
    old_asset.write_text("old asset")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir, build_html="<html>NEW</html>")
    calls = tmp_path / "npm-calls.log"
    during_build = tmp_path / "live-bundle-during-build.html"

    proc = _run_rebuild_script(
        tmp_path, bin_dir,
        extra_env={
            "NPM_CALLS_FILE": str(calls),
            "LIVE_BUNDLE_FILE": str(index),
            "LIVE_SNAPSHOT_FILE": str(during_build),
        },
    )
    assert proc.returncode == 0, proc.stderr
    assert "desktop rebuild succeeded" in proc.stdout, proc.stdout
    # While the build subprocess ran, the old live bundle was still in place.
    assert during_build.read_text() == "<html>OLD</html>"
    # The swapped bundle is live and old assets are gone; no staging/trash left.
    assert index.read_text() == "<html>NEW</html>"
    assert not old_asset.exists()
    assert not list((tmp_path / "static").glob(".desktop-shell-build-*"))
    assert not list((tmp_path / "static").glob(".desktop-shell-trash-*"))
    # Build was told to write to a staging directory, not into static/desktop.
    build_calls = [l for l in calls.read_text().splitlines() if l.startswith("run build")]
    assert len(build_calls) == 1
    out_idx = build_calls[0].split("--outDir ", 1)[1]
    assert ".desktop-shell-build-" in out_idx and out_idx != str(static_dir)


def test_script_uses_npm_ci_and_writes_deps_marker(tmp_path):
    """`npm ci` installs from the lockfile without rewriting it, and the
    shell's manifest+lock marker lets the next rebuild skip the install."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    lock = tmp_path / "desktop" / "package-lock.json"
    lock.write_text('{"lockfileVersion":3}')
    (tmp_path / "desktop" / "node_modules").mkdir()  # exists, no deps marker yet
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir)
    calls = tmp_path / "npm-calls.log"

    proc = _run_rebuild_script(tmp_path, bin_dir, extra_env={"NPM_CALLS_FILE": str(calls)})
    assert proc.returncode == 0, proc.stderr
    lines = calls.read_text().splitlines()
    assert any(l.startswith("ci ") for l in lines), lines
    assert not any(l.startswith("install") for l in lines), lines
    import hashlib
    combined = (tmp_path / "desktop" / "package.json").read_bytes() + lock.read_bytes()
    assert (tmp_path / "desktop" / "node_modules" / ".taos-deps-shell-lock").read_text() == \
        hashlib.sha256(combined).hexdigest()


def test_script_skips_install_when_lock_hash_matches(tmp_path):
    """A matching node_modules/.taos-deps-shell-lock marker skips npm ci/install."""
    import hashlib
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    lock = tmp_path / "desktop" / "package-lock.json"
    lock.write_text('{"lockfileVersion":3}')
    nm = tmp_path / "desktop" / "node_modules"
    nm.mkdir()
    combined = (tmp_path / "desktop" / "package.json").read_bytes() + lock.read_bytes()
    (nm / ".taos-deps-shell-lock").write_text(hashlib.sha256(combined).hexdigest())
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir, ci_rc=1, install_rc=1)  # must not be called
    calls = tmp_path / "npm-calls.log"

    proc = _run_rebuild_script(tmp_path, bin_dir, extra_env={"NPM_CALLS_FILE": str(calls)})
    assert proc.returncode == 0, proc.stderr
    assert "dependencies unchanged" in proc.stdout, proc.stdout
    lines = calls.read_text().splitlines()
    assert lines and all(l.startswith("run build") for l in lines), lines


def test_script_falls_back_to_npm_install_and_restores_lockfile(tmp_path):
    """npm ci failure falls back to npm install, restores package-lock.json,
    and still builds."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    (tmp_path / "desktop" / "package-lock.json").write_text('{"lockfileVersion":3}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir, ci_rc=1, install_rc=0)
    npm_calls = tmp_path / "npm-calls.log"
    git_calls = tmp_path / "git-calls.log"

    proc = _run_rebuild_script(
        tmp_path, bin_dir,
        extra_env={"NPM_CALLS_FILE": str(npm_calls), "GIT_CALLS_FILE": str(git_calls)},
    )
    assert proc.returncode == 0, proc.stderr
    assert "falling back to npm install" in proc.stderr, proc.stderr
    lines = npm_calls.read_text().splitlines()
    assert any(l.startswith("ci ") for l in lines), lines
    assert any(l.startswith("install ") for l in lines), lines
    assert any(l.startswith("run build") for l in lines), lines
    assert "checkout -- package-lock.json" in git_calls.read_text()
    assert index.read_text() == "<html>rebuilt</html>"
    # A fallback install resolved its own dependency tree; never certify it
    # against the restored lockfile.
    assert not (tmp_path / "desktop" / "node_modules" / ".taos-deps-shell-lock").exists()


def test_script_reinstalls_when_package_json_changes(tmp_path):
    """Changing package.json (even with an unchanged lockfile) re-runs npm."""
    import hashlib
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    pkg = tmp_path / "desktop" / "package.json"
    pkg.write_text('{"name":"x"}')
    lock = tmp_path / "desktop" / "package-lock.json"
    lock.write_text('{"lockfileVersion":3}')
    nm = tmp_path / "desktop" / "node_modules"
    nm.mkdir()
    old_combined = pkg.read_bytes() + lock.read_bytes()
    (nm / ".taos-deps-shell-lock").write_text(hashlib.sha256(old_combined).hexdigest())
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    pkg.write_text('{"name":"x","dependencies":{"new-dep":"^1.0.0"}}')
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir)
    calls = tmp_path / "npm-calls.log"

    proc = _run_rebuild_script(tmp_path, bin_dir, extra_env={"NPM_CALLS_FILE": str(calls)})
    assert proc.returncode == 0, proc.stderr
    lines = calls.read_text().splitlines()
    assert any(l.startswith("ci ") for l in lines), lines
    new_combined = pkg.read_bytes() + lock.read_bytes()
    assert (nm / ".taos-deps-shell-lock").read_text() == hashlib.sha256(new_combined).hexdigest()


def test_script_keeps_old_bundle_when_build_fails(tmp_path):
    """A failed staged build leaves the live bundle intact and logs FAILED."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir, build_rc=1)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert "FAILED -- keeping the existing bundle" in proc.stdout, proc.stdout
    assert index.read_text() == "<html>OLD</html>"
    assert not list((tmp_path / "static").glob(".desktop-shell-build-*"))
    assert not list((tmp_path / "static").glob(".desktop-shell-trash-*"))


def test_script_keeps_backup_when_competing_bundle_is_incomplete(tmp_path):
    """A competing dir without index.html must not discard the complete backup."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    index = static_dir / "index.html"
    index.write_text("<html>OLD</html>")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index, (old, old))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    _npm_shim(bin_dir)
    # Simulate a competing publisher creating a provenance-only directory in
    # the gap: rename then fails because the destination is non-empty.
    py = bin_dir / "python3"
    py.write_text(
        "#!/bin/bash\n"
        "mkdir -p static/desktop\n"
        "printf 'sha' > static/desktop/.taos-bundle-provenance\n"
        "exit 1\n"
    )
    py.chmod(0o755)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 1
    assert "incomplete competing directory" in proc.stderr, proc.stderr
    trash = list((tmp_path / "static").glob(".desktop-shell-trash-*"))
    assert len(trash) == 1 and (trash[0] / "index.html").read_text() == "<html>OLD</html>"
    assert not list((tmp_path / "static").glob(".desktop-shell-build-*"))


