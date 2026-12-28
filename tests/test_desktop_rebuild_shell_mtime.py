"""Shell tests for rebuild-desktop.sh mtime/git skip heuristics."""
from __future__ import annotations

import os
import shlex
import subprocess
import time
from pathlib import Path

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
    """Fake npm for the shell rebuild script."""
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


def test_script_rebuilds_when_a_dirty_build_input_is_older_than_the_bundle(tmp_path):
    """Shell counterpart: git-reported dirty build inputs beat the mtime scan."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(tmp_path / "desktop" / "package.json", (old, old))
    os.utime(bundle, (time.time(), time.time()))
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0, status_out=" M desktop/package.json\n")
    _npm_shim(bin_dir)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert "bundle is current" not in proc.stdout, proc.stdout
    assert "rebuilding" in proc.stdout, proc.stdout


def test_script_keeps_mtime_skip_when_git_cannot_verify_the_tree(tmp_path):
    """Shell counterpart: a git-less install keeps the mtime skip."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(tmp_path / "desktop" / "package.json", (old, old))
    os.utime(bundle, (time.time(), time.time()))
    bin_dir = tmp_path / "bin"
    # git present but unable to answer anything (no repo / broken .git).
    shim = bin_dir / "git"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim.write_text("#!/bin/bash\nexit 128\n")
    shim.chmod(0o755)
    npm = bin_dir / "npm"
    npm.write_text("#!/bin/bash\nexit 1\n")  # a rebuild here would fail loudly
    npm.chmod(0o755)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert "bundle is current" in proc.stdout, proc.stdout


def test_script_ignores_node_modules_package_json_mtimes(tmp_path):
    """An npm install alone must not look like a stale bundle.

    The config scan walked node_modules, where npm rewrites thousands of
    package.json files on every install -- a false-positive full rebuild of the
    exact class this card is about.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(tmp_path / "desktop" / "package.json", (old, old))
    os.utime(bundle, (time.time() - 300, time.time() - 300))
    dep = tmp_path / "desktop" / "node_modules" / "left-pad"
    dep.mkdir(parents=True)
    (dep / "package.json").write_text('{"name":"left-pad"}')  # written just now
    bin_dir = tmp_path / "bin"
    _git_shim(bin_dir, status_rc=0)
    npm = bin_dir / "npm"
    npm.write_text("#!/bin/bash\nexit 1\n")
    npm.chmod(0o755)

    proc = _run_rebuild_script(tmp_path, bin_dir)
    assert proc.returncode == 0, proc.stderr
    assert "bundle is current" in proc.stdout, proc.stdout
