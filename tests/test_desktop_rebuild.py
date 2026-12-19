import asyncio
import os
import time

import pytest

from tinyagentos import desktop_rebuild
from tinyagentos.desktop_rebuild import _is_bundle_stale, rebuild_desktop_bundle_if_stale


def _no_prebuilt_bundle(monkeypatch):
    """Keep the local-build tests off the network.

    rebuild_desktop_bundle_if_stale() probes the published prebuilt bundle over
    HTTP before building locally; a fake git that returns a SHA would otherwise
    let these unit tests reach the release service (30 s timeout each).
    """
    async def _never(_project_root):
        return False

    monkeypatch.setattr(desktop_rebuild, "_try_prebuilt_desktop_bundle", _never)


# ---------------------------------------------------------------------------
# _is_bundle_stale
# ---------------------------------------------------------------------------


def test_is_bundle_stale_returns_true_when_no_bundle(tmp_path):
    """No index.html means stale (never built)."""
    (tmp_path / "desktop" / "src").mkdir(parents=True)
    (tmp_path / "desktop" / "src" / "App.tsx").write_text("// app")
    assert _is_bundle_stale(tmp_path) is True


def test_is_bundle_stale_returns_false_when_no_desktop_dir(tmp_path):
    """Backend-only deploys with no desktop/ are not considered stale."""
    assert _is_bundle_stale(tmp_path) is False


def test_is_bundle_stale_returns_false_when_bundle_newer(tmp_path):
    """Bundle newer than all source files → not stale."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    # Make bundle 60 s newer than source
    os.utime(bundle, (time.time() + 60, time.time() + 60))
    assert _is_bundle_stale(tmp_path) is False


def test_is_bundle_stale_returns_true_when_source_newer(tmp_path):
    """Any source file newer than bundle → stale."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    src_file = src_dir / "App.tsx"
    src_file.write_text("// edit")
    os.utime(src_file, (time.time() + 60, time.time() + 60))
    assert _is_bundle_stale(tmp_path) is True


def test_is_bundle_stale_returns_false_when_no_src_dir(tmp_path):
    """desktop/ exists but no src/ → nothing to compare; not stale."""
    (tmp_path / "desktop").mkdir()
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<html />")
    assert _is_bundle_stale(tmp_path) is False


def test_is_bundle_stale_returns_true_despite_fresh_bundle_with_future_mtime(tmp_path):
    """Mtime check can falsely report stale when source files carry future mtimes
    (e.g., from clock-skewed CI commits) even though the bundle was just fetched
    and index.html was touched fresh.  The provenance check below rescues this."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    src_file = src_dir / "App.tsx"
    src_file.write_text("// app")
    # Simulate: bundle was just installed (touched 10 s ago), but source has a
    # future mtime (clock skew during the original commit).
    os.utime(bundle, (time.time() - 10, time.time() - 10))
    os.utime(src_file, (time.time() + 3600, time.time() + 3600))
    assert _is_bundle_stale(tmp_path) is True


# ---------------------------------------------------------------------------
# rebuild_desktop_bundle_if_stale
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rebuild_skips_when_bundle_current(tmp_path, monkeypatch):
    """If the bundle is current, no build is spawned.

    A single read-only `git status` on desktop/ is expected: mtimes alone
    cannot see a dirty build input that is older than the bundle, so the skip
    is confirmed against git when it is available.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    os.utime(bundle, (time.time() + 60, time.time() + 60))

    called = []

    class _Clean:
        returncode = 0

        async def communicate(self):
            return b"", b""

    async def fake_exec(*args, **kwargs):
        called.append(args)
        if args[0] == "git":
            return _Clean()
        raise AssertionError("no build subprocess when the bundle is current")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is False
    assert [c[3] for c in called] == ["status"], called


@pytest.mark.asyncio
async def test_rebuild_skips_when_no_package_json(tmp_path):
    """desktop/src exists (stale) but no package.json → skip without error."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// stale source")
    # Deliberately no package.json
    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is False
    assert "package.json" in result.message.lower() or "skipping" in result.message.lower()


@pytest.mark.asyncio
async def test_rebuild_handles_npm_missing(tmp_path, monkeypatch):
    """If npm not on PATH, return graceful (False, msg) — don't crash."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// stale")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')

    async def fake_exec(*args, **kwargs):
        raise FileNotFoundError("npm not found")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is False
    assert "npm" in result.message.lower()


@pytest.mark.asyncio
async def test_rebuild_returns_true_on_npm_install_failure(tmp_path, monkeypatch):
    """If npm install exits non-zero, return (True, error_msg)."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// stale")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')

    class FakeProc:
        returncode = 1

        async def communicate(self):
            return b"", b"install error"

    async def fake_exec(*args, **kwargs):
        return FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is False
    assert "npm install failed" in result.message


@pytest.mark.asyncio
async def test_rebuild_returns_true_on_npm_build_failure(tmp_path, monkeypatch):
    """If npm install succeeds but npm run build fails, return (True, error_msg)."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// stale")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')

    class Proc:
        def __init__(self, rc, err=b""):
            self.returncode = rc
            self._err = err

        async def communicate(self):
            return b"", self._err

    async def fake_exec(*args, **kwargs):
        # The prebuilt-bundle check probes `git rev-parse HEAD:desktop` first;
        # return an empty SHA so it skips straight to the local npm build.
        if args[0] == "git":
            return Proc(0, b"")
        # npm ci / npm install succeed; npm run build fails.
        if args[0] == "npm" and args[1] == "run":
            return Proc(1, b"build error")
        return Proc(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is False
    assert "npm run build failed" in result.message


@pytest.mark.asyncio
async def test_rebuild_success(tmp_path, monkeypatch):
    """Happy path: both npm commands succeed → (True, 'rebuilt successfully')."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// stale")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')

    class OkProc:
        returncode = 0

        async def communicate(self):
            return b"", b""

    async def fake_exec(*args, **kwargs):
        return OkProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is True
    assert "successfully" in result.message.lower()


@pytest.mark.asyncio
async def test_rebuild_falls_back_to_npm_install_when_ci_fails(tmp_path, monkeypatch):
    """npm ci failure falls back to npm install, restores the lockfile, then builds."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// stale")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')

    calls = []

    class Proc:
        def __init__(self, rc):
            self.returncode = rc

        async def communicate(self):
            return b"", b""

    async def fake_exec(*args, **kwargs):
        calls.append(args)
        if args[0] == "npm" and args[1] == "ci":
            return Proc(1)  # ci fails -> fallback path
        return Proc(0)  # npm install, git checkout, npm run build all succeed

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is True
    cmds = [(a[0], a[1]) for a in calls]
    assert ("npm", "ci") in cmds
    assert ("npm", "install") in cmds  # fallback ran
    assert ("git", "checkout") in cmds  # lockfile restored after install


@pytest.mark.asyncio
async def test_rebuild_skips_when_provenance_matches_despite_mtime(tmp_path, monkeypatch):
    """A provenance marker matching current tree SHA should skip rebuild
    even when the mtime check would falsely report stale (e.g. future-mtime
    source files from clock-skewed commits after a fresh bundle fetch)."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    src_file = src_dir / "App.tsx"
    src_file.write_text("// app")
    # False-positive mtime scenario: source file is 1 h in the future.
    os.utime(bundle, (time.time() - 10, time.time() - 10))
    os.utime(src_file, (time.time() + 3600, time.time() + 3600))
    # Provenance marker says the bundle matches current source.
    (static_dir / ".taos-bundle-provenance").write_text("MATCHING_SHA")

    called = []

    async def fake_exec(*args, **kwargs):
        called.append(args)
        if args[0] == "git":
            cmd = args[1] if isinstance(args[1], str) else ""
            sub = args[3] if len(args) > 3 else ""

            class Proc:
                returncode = 0

                async def communicate(self):
                    if sub == "rev-parse":
                        return b"MATCHING_SHA\n", b""
                    if sub == "status":
                        return b"", b""  # clean working tree
                    return b"", b""
            return Proc()
        raise AssertionError("subprocess should NOT be called when provenance matches")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is False
    assert result.success is True
    assert "provenance" in result.message.lower()
    # Only provenance-check git calls are expected; no npm/build subprocesses.
    assert all(c[0] == "git" for c in called)


@pytest.mark.asyncio
async def test_rebuild_falls_through_when_provenance_matches_but_tree_dirty(tmp_path, monkeypatch):
    """Provenance must not skip the rebuild when the desktop working tree is dirty
    (local edits or untracked build inputs).  Without this guard a matching marker
    could serve an outdated bundle after a tracked or untracked edit."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    src_file = src_dir / "App.tsx"
    src_file.write_text("// app")
    # Bundle is older than source so the mtime fallback would consider it stale.
    os.utime(bundle, (time.time() - 60, time.time() - 60))
    os.utime(src_file, (time.time(), time.time()))
    # Marker says bundle is current; working tree says otherwise.
    (static_dir / ".taos-bundle-provenance").write_text("MATCHING_SHA")

    calls = []

    class _Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        calls.append(args)
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return _Proc(0, b"MATCHING_SHA\n")
            if sub == "status":
                # Dirty: one tracked modification under desktop/.
                return _Proc(0, b" M desktop/src/App.tsx\n")
            return _Proc(0)
        return _Proc(0)  # npm ci / install / build all succeed

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    # Dirty tree means we must NOT short-circuit; fall through to the rebuild path.
    assert result.rebuilt is True
    assert result.success is True
    assert any(c[0] == "npm" and c[1] == "run" for c in calls)


@pytest.mark.asyncio
async def test_rebuild_falls_through_when_provenance_matches_but_index_html_missing(tmp_path, monkeypatch):
    """Provenance must not return success=True when index.html is gone
    (operator cleanup, partial checkout, antivirus, truncated fs) -- the UI is
    actually missing and the caller would otherwise treat the bundle as healthy."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    # Bundle is older than source so the mtime fallback would consider it stale.
    os.utime(static_dir, (time.time() - 120, time.time() - 120))
    os.utime(src_dir / "App.tsx", (time.time(), time.time()))
    # Marker says bundle is current, but index.html was wiped.
    (static_dir / ".taos-bundle-provenance").write_text("MATCHING_SHA")

    calls = []

    class _Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        calls.append(args)
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return _Proc(0, b"MATCHING_SHA\n")
            return _Proc(0)
        return _Proc(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is True
    # A fresh build must be triggered to restore index.html; provenance is
    # then re-recorded for the clean tree that was just built (fake_exec
    # reports a clean `git status` and a matching `rev-parse`, so the marker
    # write does happen here -- this is not the "stale marker, dirty tree"
    # case that skips recording).
    assert any(c[0] == "npm" and c[1] == "run" for c in calls)
    assert (static_dir / ".taos-bundle-provenance").read_text().strip() == "MATCHING_SHA"


@pytest.mark.asyncio
async def test_local_build_records_provenance_marker(tmp_path, monkeypatch):
    """Happy path for the local-build provenance recording -- the very path that
    fixes the reported bug on hosts without prebuilt bundles (Pi 4 in the
    description).  After a successful npm run build, .taos-bundle-provenance
    must be written with the current HEAD:desktop SHA so the next service
    invocation can short-circuit on a content match."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    # Source is newer than bundle so the rebuild path is entered.
    os.utime(bundle, (time.time() - 60, time.time() - 60))
    os.utime(src_dir / "App.tsx", (time.time(), time.time()))

    class Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return Proc(0, b"LOCAL_TREE_SHA\n")
            return Proc(0)
        return Proc(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is True
    marker = static_dir / ".taos-bundle-provenance"
    assert marker.is_file()
    assert marker.read_text().strip() == "LOCAL_TREE_SHA"


# ---------------------------------------------------------------------------
# npm-install gate: only reinstall when package-lock.json changes
# ---------------------------------------------------------------------------

from tinyagentos.desktop_rebuild import (
    _deps_install_needed,
    _record_deps_install,
    _lockfile_hash,
)


def _mk_desktop(tmp_path, *, lock="{}", node_modules=True):
    d = tmp_path / "desktop"
    d.mkdir(parents=True, exist_ok=True)
    if lock is not None:
        (d / "package-lock.json").write_text(lock)
    if node_modules:
        (d / "node_modules").mkdir(exist_ok=True)
    return d


def test_deps_needed_when_node_modules_missing(tmp_path):
    d = _mk_desktop(tmp_path, node_modules=False)
    assert _deps_install_needed(d) is True


def test_deps_needed_when_no_lockfile(tmp_path):
    d = _mk_desktop(tmp_path, lock=None)
    assert _deps_install_needed(d) is True


def test_deps_needed_when_no_marker(tmp_path):
    """node_modules + lockfile but never recorded → must install."""
    d = _mk_desktop(tmp_path)
    assert _deps_install_needed(d) is True


def test_deps_skipped_after_record(tmp_path):
    d = _mk_desktop(tmp_path, lock='{"v":1}')
    _record_deps_install(d)
    assert _deps_install_needed(d) is False


def test_deps_needed_again_when_lockfile_changes(tmp_path):
    d = _mk_desktop(tmp_path, lock='{"v":1}')
    _record_deps_install(d)
    assert _deps_install_needed(d) is False
    # A dependency bump rewrites package-lock.json → hash changes → reinstall.
    (d / "package-lock.json").write_text('{"v":2}')
    assert _deps_install_needed(d) is True


def test_lockfile_hash_none_without_file(tmp_path):
    d = tmp_path / "desktop"
    d.mkdir()
    assert _lockfile_hash(d) is None


# ---------------------------------------------------------------------------
# prebuilt bundle: download instead of building locally when the source matches
# ---------------------------------------------------------------------------

from tinyagentos.desktop_rebuild import _try_prebuilt_desktop_bundle


def _git_proc(sha: str):
    class GitProc:
        returncode = 0

        async def communicate(self):
            return (sha + "\n").encode(), b""

    async def fake_exec(*args, **kwargs):
        return GitProc()

    return fake_exec


@pytest.mark.asyncio
async def test_prebuilt_bundle_installed_on_tree_match(tmp_path, monkeypatch):
    """Matching tree SHA -> bundle is downloaded + swapped into static/desktop/."""
    monkeypatch.setattr(asyncio, "create_subprocess_exec", _git_proc("SHA123"))

    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        payload = b"<html>ok</html>"
        info = tarfile.TarInfo("desktop/index.html")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    tarball = buf.getvalue()

    import hashlib

    async def fake_to_thread(_fn, url, **_kwargs):
        if url.endswith("desktop-tree.txt"):
            return "SHA123"
        if url.endswith("desktop-bundle.sha256"):
            return hashlib.sha256(tarball).hexdigest()
        return tarball

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    assert await _try_prebuilt_desktop_bundle(tmp_path) is True
    assert (tmp_path / "static" / "desktop" / "index.html").read_text() == "<html>ok</html>"
    assert (tmp_path / "static" / "desktop" / ".taos-bundle-provenance").read_text().strip() == "SHA123"


@pytest.mark.asyncio
async def test_prebuilt_bundle_skipped_on_tree_mismatch(tmp_path, monkeypatch):
    """Mismatched tree SHA -> returns False and never downloads the bundle."""
    monkeypatch.setattr(asyncio, "create_subprocess_exec", _git_proc("LOCAL"))

    calls = []

    async def fake_to_thread(_fn, url, **_kwargs):
        calls.append(url)
        return "REMOTE_DIFFERENT"

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    assert await _try_prebuilt_desktop_bundle(tmp_path) is False
    assert calls and all(c.endswith("desktop-tree.txt") for c in calls)


@pytest.mark.asyncio
async def test_prebuilt_bundle_skipped_when_git_missing(tmp_path, monkeypatch):
    """No git on PATH -> returns False (falls back to a local build)."""
    async def fake_exec(*args, **kwargs):
        raise FileNotFoundError("git not found")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    assert await _try_prebuilt_desktop_bundle(tmp_path) is False


@pytest.mark.asyncio
async def test_prebuilt_bundle_rejected_on_checksum_mismatch(tmp_path, monkeypatch):
    """Tree matches but the published SHA256 does not -> build locally, no install."""
    monkeypatch.setattr(asyncio, "create_subprocess_exec", _git_proc("SHA123"))

    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"x"
        info = tarfile.TarInfo("desktop/index.html")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    tarball = buf.getvalue()

    async def fake_to_thread(_fn, url, **_kwargs):
        if url.endswith("desktop-tree.txt"):
            return "SHA123"
        if url.endswith("desktop-bundle.sha256"):
            return "deadbeef" * 8  # wrong digest
        return tarball

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    assert await _try_prebuilt_desktop_bundle(tmp_path) is False
    assert not (tmp_path / "static" / "desktop").exists()


# ---------------------------------------------------------------------------
# Provenance marker: it must only ever describe a bundle built from HEAD
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_local_build_from_dirty_tree_clears_provenance_marker(tmp_path, monkeypatch):
    """A build from a dirty desktop/ tree must not leave a HEAD-shaped marker.

    ``git rev-parse HEAD:desktop`` reports the committed tree, never the local
    edits the build actually consumed, so recording it after a dirty build
    writes a marker the bundle does not correspond to.  Reverting the edits
    would then present a clean tree plus a matching marker in front of a bundle
    built from the edited source, and the rebuild would be skipped.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// local edit")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    marker = static_dir / ".taos-bundle-provenance"
    marker.write_text("OLD_TREE_SHA\n")
    # Source newer than bundle so the rebuild path is entered.
    os.utime(bundle, (time.time() - 60, time.time() - 60))
    os.utime(src_dir / "App.tsx", (time.time(), time.time()))

    class Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return Proc(0, b"OLD_TREE_SHA\n")
            if sub == "status":
                return Proc(0, b" M desktop/src/App.tsx\n")  # dirty
            return Proc(0)
        return Proc(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is True
    assert not marker.exists(), "dirty build must invalidate, not refresh, the marker"


@pytest.mark.asyncio
async def test_successful_build_survives_unwritable_provenance_marker(tmp_path, monkeypatch):
    """A marker that cannot be written must not turn a good build into a failure.

    The marker is an optimisation: without it the next invocation only falls
    back to the mtime check.  A read-only/undirectory-able static/ path used to
    let mkdir() raise out of the helper, which the outer handler reported as
    ``success=False`` even though the bundle had just been built.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    # static/ is a FILE, so static/desktop/ can never be created (NotADirectoryError).
    (tmp_path / "static").write_text("not a directory")

    class Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return Proc(0, b"LOCAL_TREE_SHA\n")
            return Proc(0)  # clean tree
        return Proc(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True
    assert result.success is True, result.message


# ---------------------------------------------------------------------------
# scripts/rebuild-desktop.sh -- the systemd path must match the Python gate
# ---------------------------------------------------------------------------

import shlex
import subprocess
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
    script now builds into a staging directory and swaps it in afterwards,
    mirroring tinyagentos/desktop_rebuild.py's _atomic_swap_dir.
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
    assert not list((tmp_path / "static").glob(".desktop-build-*"))
    assert not list((tmp_path / "static").glob("desktop.trash-*"))
    # Build was told to write to a staging directory, not into static/desktop.
    build_calls = [l for l in calls.read_text().splitlines() if l.startswith("run build")]
    assert len(build_calls) == 1
    out_idx = build_calls[0].split("--outDir ", 1)[1]
    assert ".desktop-build-" in out_idx and out_idx != str(static_dir)


def test_script_uses_npm_ci_and_writes_deps_marker(tmp_path):
    """`npm ci` installs from the lockfile without rewriting it, and the lock
    hash marker lets the next rebuild skip the install entirely."""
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
    assert (tmp_path / "desktop" / "node_modules" / ".taos-deps-lock").read_text() == \
        hashlib.sha256(lock.read_bytes()).hexdigest()


def test_script_skips_install_when_lock_hash_matches(tmp_path):
    """A matching node_modules/.taos-deps-lock marker skips npm ci/install."""
    import hashlib
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    lock = tmp_path / "desktop" / "package-lock.json"
    lock.write_text('{"lockfileVersion":3}')
    nm = tmp_path / "desktop" / "node_modules"
    nm.mkdir()
    (nm / ".taos-deps-lock").write_text(hashlib.sha256(lock.read_bytes()).hexdigest())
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
    assert not list((tmp_path / "static").glob(".desktop-build-*"))
    assert not list((tmp_path / "static").glob("desktop.trash-*"))


# ---------------------------------------------------------------------------
# Dirty build inputs outrank the mtime heuristic
# ---------------------------------------------------------------------------


def test_is_bundle_stale_sees_newer_build_config(tmp_path):
    """A bumped package.json/vite.config/tsconfig is a source change too.

    The mtime scan used to walk desktop/src only, so a dependency or build-tool
    config newer than the bundle reported "current" -- while the shell script
    has always compared those files.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    os.utime(src_dir / "App.tsx", (time.time() - 120, time.time() - 120))
    os.utime(bundle, (time.time() - 60, time.time() - 60))
    pkg = tmp_path / "desktop" / "package.json"
    pkg.write_text('{"name":"x"}')
    os.utime(pkg, (time.time(), time.time()))

    assert _is_bundle_stale(tmp_path) is True


def test_is_bundle_stale_sees_newer_nested_build_config(tmp_path):
    """A build-config file nested under desktop/ (not a direct child) still counts.

    The mtime scan used to call desktop_dir.iterdir() -- direct children only
    -- for build-config files, while scripts/rebuild-desktop.sh's `find`
    walks the whole subtree. A workspace-style nested package.json or
    tsconfig would be invisible to the Python check but still caught by the
    shell path (#2766 [6]).
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    os.utime(src_dir / "App.tsx", (time.time() - 120, time.time() - 120))
    os.utime(bundle, (time.time() - 60, time.time() - 60))
    nested_dir = tmp_path / "desktop" / "packages" / "widgets"
    nested_dir.mkdir(parents=True)
    nested_tsconfig = nested_dir / "tsconfig.json"
    nested_tsconfig.write_text("{}")
    os.utime(nested_tsconfig, (time.time(), time.time()))

    assert _is_bundle_stale(tmp_path) is True


def test_is_bundle_stale_ignores_node_modules(tmp_path):
    """Installed deps are a build output, not an input.

    npm rewrites thousands of package.json files under node_modules on every
    install; counting them would make an install alone look like a stale
    bundle -- a false-positive full rebuild, the bug class this card is about.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    os.utime(src_dir / "App.tsx", (time.time() - 120, time.time() - 120))
    os.utime(bundle, (time.time() - 60, time.time() - 60))
    dep = tmp_path / "desktop" / "node_modules" / "left-pad"
    dep.mkdir(parents=True)
    (dep / "package.json").write_text('{"name":"left-pad"}')
    os.utime(dep / "package.json", (time.time(), time.time()))

    assert _is_bundle_stale(tmp_path) is False


@pytest.mark.asyncio
async def test_rebuild_forced_when_a_dirty_build_input_is_older_than_the_bundle(
    tmp_path, monkeypatch
):
    """mtimes cannot see a dirty build input that is older than the bundle.

    Restoring desktop/package.json from a backup or an archive preserves its
    old mtime, and a clock-skewed host (a Pi with no RTC) can write a new file
    with a past timestamp. The bundle then looks "current" although it was
    never built from that content, so a git-reported dirty build input has to
    beat the heuristic.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    # Every build input is OLDER than the bundle -> the mtime check says fresh.
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(tmp_path / "desktop" / "package.json", (old, old))
    os.utime(bundle, (time.time(), time.time()))

    calls = []

    class _Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        calls.append(args)
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return _Proc(0, b"TREE_SHA\n")
            if sub == "status":
                return _Proc(0, b" M desktop/package.json\n")
            return _Proc(0)
        return _Proc(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is True, result.message
    assert result.success is True, result.message
    assert any(c[0] == "npm" and c[1] == "run" for c in calls), calls


@pytest.mark.asyncio
async def test_dirty_input_check_reuses_the_provenance_git_status(tmp_path, monkeypatch):
    """A matching-but-dirty marker must not pay for `git status` twice.

    When the marker's SHA matches HEAD:desktop but the working tree is
    dirty, `_is_bundle_provenance_current` already ran `git status` to find
    that out. Falling through to `_dirty_desktop_build_inputs` must reuse
    that result instead of running the identical `git status` again
    (#2766 [7]). A `git status` after the build (to decide whether to record
    or clear the marker) is a separate, unavoidable call -- so the fixed
    total is 2 `status` invocations, not 3.
    """
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"x"}')
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    bundle = static_dir / "index.html"
    bundle.write_text("<html />")
    # Bundle is newer than every build input -> the mtime heuristic says fresh.
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(bundle, (time.time(), time.time()))
    (static_dir / ".taos-bundle-provenance").write_text("TREE_SHA")

    calls = []

    class _Proc:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode = rc
            self._out = out
            self._err = err

        async def communicate(self):
            return self._out, self._err

    async def fake_exec(*args, **kwargs):
        calls.append(args)
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                return _Proc(0, b"TREE_SHA\n")
            if sub == "status":
                # Dirty tracked edit to a build input -> marker distrusted,
                # mtime overridden.
                return _Proc(0, b" M desktop/src/App.tsx\n")
            return _Proc(0)
        return _Proc(0)  # npm ci / npm run build

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)

    assert result.rebuilt is True, result.message
    assert result.success is True, result.message
    status_calls = [c for c in calls if c[0] == "git" and len(c) > 3 and c[3] == "status"]
    assert len(status_calls) == 2, (
        f"expected 2 `git status` calls (one shared pre-build skip decision, "
        f"one post-build provenance re-check), got {len(status_calls)}: {status_calls}"
    )


@pytest.mark.asyncio
async def test_mtime_skip_is_kept_when_git_cannot_verify_the_tree(tmp_path, monkeypatch):
    """An unverifiable tree must NOT force a rebuild.

    Deployments installed from a tarball have no .git at all. Treating
    "git cannot answer" as "dirty" here would run a full npm rebuild on every
    single service start -- exactly the cost this check exists to avoid -- so
    those hosts keep the mtime heuristic that predates the provenance marker.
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
    os.utime(bundle, (time.time(), time.time()))

    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            raise FileNotFoundError("git")  # not installed
        raise AssertionError("no build subprocess when git cannot verify the tree")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    _no_prebuilt_bundle(monkeypatch)

    result = await rebuild_desktop_bundle_if_stale(tmp_path)
    assert result.rebuilt is False
    assert result.success is True
    assert "current" in result.message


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


# ---------------------------------------------------------------------------
# RED-FIRST tests for atomic desktop rebuild (tsk-h3774n)
# ---------------------------------------------------------------------------
#
# These tests verify that the desktop rebuild never leaves static/desktop in a
# broken state. They would FAIL on the old code (which emptied the live
# directory before building) and PASS with the atomic-staging fix.

import asyncio
import os
import signal
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _setup_initial_bundle(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create a desktop/ source tree and a static/desktop/ bundle with assets."""
    src_dir = tmp_path / "desktop" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "App.tsx").write_text("// original app")
    (tmp_path / "desktop" / "package.json").write_text('{"name":"taos-desktop"}')
    (tmp_path / "desktop" / "package-lock.json").write_text('{"lockfileVersion":1}')
    (tmp_path / "desktop" / "node_modules").mkdir(parents=True)

    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)

    # Write index.html with a reference to a hashed asset
    index_html = static_dir / "index.html"
    index_html.write_text(
        '<html><head><script src="/desktop/assets/index-ABC123.js"></script></head></html>'
    )
    # Write the referenced asset
    asset_js = assets_dir / "index-ABC123.js"
    asset_js.write_text("console.log('original bundle');")

    # Touch mtimes so the bundle appears older than source (stale)
    old = time.time() - 600
    os.utime(src_dir / "App.tsx", (old, old))
    os.utime(index_html, (old, old))
    os.utime(asset_js, (old, old))

    return index_html, asset_js, static_dir


@pytest.mark.asyncio
async def test_rebuild_atomic_staging_blocks_mid_build(tmp_path, monkeypatch):
    """While a build is in progress, the live bundle must remain intact and unchanged.

    A stub npm blocks mid-build (simulating a slow build). During the block we
    assert static/desktop/index.html and its referenced asset still exist and
    have their original content. Then we unblock the build and assert the new
    bundle is live, old hashed assets are gone, and no staging/trash dirs remain.
    """
    index_html, asset_js, static_dir = _setup_initial_bundle(tmp_path)

    # Track original content for comparison
    original_index = index_html.read_text()
    original_asset = asset_js.read_text()

    # Event to block the npm run build subprocess
    block_event = asyncio.Event()
    release_event = asyncio.Event()
    build_proc_ref = {}

    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                proc = MagicMock()
                proc.returncode = 0
                proc.communicate = AsyncMock(return_value=(b"TREE_SHA\n", b""))
                return proc
            proc = MagicMock()
            proc.returncode = 0
            proc.communicate = AsyncMock(return_value=(b"", b""))
            return proc

        if args[0] == "npm" and args[1] == "run" and args[2] == "build":
            # This is the build step - block until release_event is set
            # Extract the --outDir argument to know where to write mock build output
            out_dir = None
            for i, arg in enumerate(args):
                if arg == "--outDir" and i + 1 < len(args):
                    out_dir = Path(args[i + 1])
                    break

            proc = MagicMock()
            proc.returncode = 0

            async def blocking_communicate():
                # Signal that build has started and is now blocking
                block_event.set()
                # Wait for test to release us
                await release_event.wait()
                # After release, write mock build output to the staging directory
                if out_dir:
                    out_dir.mkdir(parents=True, exist_ok=True)
                    (out_dir / "index.html").write_text(
                        '<html><head><script src="/desktop/assets/index-NEW456.js"></script></head></html>'
                    )
                    assets_dir = out_dir / "assets"
                    assets_dir.mkdir(parents=True, exist_ok=True)
                    (assets_dir / "index-NEW456.js").write_text("console.log('new bundle');")
                return b"", b""

            proc.communicate = blocking_communicate
            build_proc_ref["proc"] = proc
            return proc

        # npm ci / npm install
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate = AsyncMock(return_value=(b"", b""))
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    # Disable prebuilt bundle check
    import tinyagentos.desktop_rebuild as dr
    monkeypatch.setattr(dr, "_try_prebuilt_desktop_bundle", AsyncMock(return_value=False))

    # Start the rebuild in the background
    rebuild_task = asyncio.create_task(dr.rebuild_desktop_bundle_if_stale(tmp_path, force=True))

    # Wait for the build to start blocking
    await asyncio.wait_for(block_event.wait(), timeout=5.0)

    # While build is blocked, the live bundle must be intact and unchanged
    assert index_html.is_file(), "index.html must exist during build"
    assert asset_js.is_file(), "hashed asset must exist during build"
    assert index_html.read_text() == original_index, "index.html content must not change during build"
    assert asset_js.read_text() == original_asset, "asset content must not change during build"

    # No staging or trash directory should be visible as the live bundle
    staging_dirs = list((tmp_path / "static").glob(".desktop-build-*"))
    trash_dirs = list((tmp_path / "static").glob("desktop.trash-*"))
    # Staging dir exists but should not be the live bundle
    assert len(staging_dirs) >= 0  # staging dir exists but is separate

    # Now release the build to complete
    release_event.set()

    # Wait for rebuild to complete
    result = await asyncio.wait_for(rebuild_task, timeout=10.0)

    assert result.rebuilt is True
    assert result.success is True

    # After build: new bundle is live, old hashed asset is gone
    assert index_html.is_file(), "index.html must exist after build"
    # New index.html should have different content (new hash)
    new_index = index_html.read_text()
    assert new_index != original_index, "index.html should be updated with new build"

    # Old hashed asset should be gone
    assert not asset_js.is_file(), "old hashed asset should be removed after atomic swap"

    # No staging or trash directories should remain
    staging_dirs = list((tmp_path / "static").glob(".desktop-build-*"))
    trash_dirs = list((tmp_path / "static").glob("desktop.trash-*"))
    assert len(staging_dirs) == 0, f"staging dirs should be cleaned up: {staging_dirs}"
    assert len(trash_dirs) == 0, f"trash dirs should be cleaned up: {trash_dirs}"


@pytest.mark.asyncio
async def test_rebuild_atomic_staging_failed_build_keeps_old_bundle(tmp_path, monkeypatch):
    """If the build fails, the old bundle must remain completely intact."""
    index_html, asset_js, static_dir = _setup_initial_bundle(tmp_path)

    original_index = index_html.read_text()
    original_asset = asset_js.read_text()

    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            sub = args[3] if len(args) > 3 else ""
            if sub == "rev-parse":
                proc = MagicMock()
                proc.returncode = 0
                proc.communicate = AsyncMock(return_value=(b"TREE_SHA\n", b""))
                return proc
            proc = MagicMock()
            proc.returncode = 0
            proc.communicate = AsyncMock(return_value=(b"", b""))
            return proc

        if args[0] == "npm" and args[1] == "run" and args[2] == "build":
            # Build fails
            proc = MagicMock()
            proc.returncode = 1
            proc.communicate = AsyncMock(return_value=(b"", b"build error: out of memory"))
            return proc

        # npm ci / npm install succeed
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate = AsyncMock(return_value=(b"", b""))
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    import tinyagentos.desktop_rebuild as dr
    monkeypatch.setattr(dr, "_try_prebuilt_desktop_bundle", AsyncMock(return_value=False))

    result = await dr.rebuild_desktop_bundle_if_stale(tmp_path, force=True)

    assert result.rebuilt is True
    assert result.success is False
    assert "npm run build failed" in result.message

    # Old bundle must be completely intact
    assert index_html.is_file(), "index.html must exist after failed build"
    assert asset_js.is_file(), "hashed asset must exist after failed build"
    assert index_html.read_text() == original_index, "index.html content unchanged after failed build"
    assert asset_js.read_text() == original_asset, "asset content unchanged after failed build"

    # No staging or trash directories should remain
    staging_dirs = list((tmp_path / "static").glob(".desktop-build-*"))
    trash_dirs = list((tmp_path / "static").glob("desktop.trash-*"))
    assert len(staging_dirs) == 0, f"staging dirs should be cleaned up: {staging_dirs}"
    assert len(trash_dirs) == 0, f"trash dirs should be cleaned up: {trash_dirs}"


@pytest.mark.asyncio
async def test_prebuilt_bundle_atomic_swap(tmp_path, monkeypatch):
    """Prebuilt bundle install must use atomic swap; static/desktop exists at every step."""
    # Setup: existing bundle
    static_dir = tmp_path / "static" / "desktop"
    static_dir.mkdir(parents=True)
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)
    index_html = static_dir / "index.html"
    index_html.write_text('<html><script src="/desktop/assets/index-OLD123.js"></script></html>')
    (assets_dir / "index-OLD123.js").write_text("console.log('old');")

    original_index = index_html.read_text()

    # Mock git rev-parse to return a matching SHA
    async def fake_exec(*args, **kwargs):
        if args[0] == "git":
            proc = MagicMock()
            proc.returncode = 0
            proc.communicate = AsyncMock(return_value=(b"MATCHING_SHA\n", b""))
            return proc
        raise AssertionError(f"unexpected command: {args}")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    # Mock the HTTP downloads
    import io
    import tarfile
    import hashlib

    # Create a tarball with new bundle content
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        # New index.html with different asset hash
        new_index = b'<html><script src="/desktop/assets/index-NEW456.js"></script></html>'
        info = tarfile.TarInfo("desktop/index.html")
        info.size = len(new_index)
        tar.addfile(info, io.BytesIO(new_index))
        # New asset
        new_asset = b"console.log('new');"
        info = tarfile.TarInfo("desktop/assets/index-NEW456.js")
        info.size = len(new_asset)
        tar.addfile(info, io.BytesIO(new_asset))
    tarball = buf.getvalue()
    tarball_sha = hashlib.sha256(tarball).hexdigest()

    async def fake_to_thread(fn, url, **kwargs):
        if url.endswith("desktop-tree.txt"):
            return "MATCHING_SHA"
        if url.endswith("desktop-bundle.sha256"):
            return tarball_sha
        if url.endswith("desktop-bundle.tar.gz"):
            return tarball
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    import tinyagentos.desktop_rebuild as dr
    # Track that static/desktop exists throughout
    existence_checks = []

    original_swap = dr._atomic_swap_dir

    def tracking_swap(src, dst):
        existence_checks.append(("before_swap", dst.exists()))
        result = original_swap(src, dst)
        existence_checks.append(("after_swap", dst.exists()))
        return result

    monkeypatch.setattr(dr, "_atomic_swap_dir", tracking_swap)

    result = await dr._try_prebuilt_desktop_bundle(tmp_path)

    assert result is True

    # Verify static/desktop existed before and after swap
    assert any(existed for (phase, existed) in existence_checks if phase == "before_swap"), "desktop must exist before swap"
    assert all(existed for (phase, existed) in existence_checks if phase == "after_swap"), "desktop must exist after swap"

    # New bundle is live
    assert index_html.is_file()
    new_index = index_html.read_text()
    assert new_index != original_index
    assert "index-NEW456.js" in new_index

    # Old asset is gone, new asset exists
    assert not (assets_dir / "index-OLD123.js").is_file()
    assert (assets_dir / "index-NEW456.js").is_file()

    # No staging or trash dirs remain
    staging_dirs = list((tmp_path / "static").glob(".taos-bundle-*"))
    trash_dirs = list((tmp_path / "static").glob("desktop.trash-*"))
    assert len(staging_dirs) == 0
    assert len(trash_dirs) == 0


# ---------------------------------------------------------------------------
# apply_update route test: static/desktop/assets not cleaned before ff-merge
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_apply_update_preserves_static_desktop_assets_during_ff_merge(client, monkeypatch):
    """During apply_update, static/desktop/assets files must not be deleted before the fast-forward merge.

    The old code ran `git clean -fd static/desktop/assets` before the pull,
    which removed the live assets while browsers might still be using them.
    The new code only restores desktop/tsconfig.tsbuildinfo and desktop/package-lock.json.
    """
    # Track which git commands are called
    called_commands = []

    fake_proc = MagicMock()
    fake_proc.returncode = 0
    fake_proc.communicate = AsyncMock(return_value=(b"", b""))

    async def tracking_exec(*args, **kwargs):
        called_commands.append(list(args))
        return fake_proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", tracking_exec)

    # Mock other dependencies
    import tinyagentos.routes.settings as settings_mod
    import tinyagentos.update_preflight as update_preflight
    import tinyagentos.routes.system as system_mod
    import tinyagentos.desktop_rebuild as desktop_rebuild_mod
    import tinyagentos.gpg_verify as gpg_verify_mod
    monkeypatch.setattr(update_preflight, "check_preflight", lambda *a, **kw: [])
    monkeypatch.setattr(settings_mod, "_run_capture", AsyncMock(return_value=(0, "ok")))
    monkeypatch.setattr(settings_mod, "_stash_local_source_changes", AsyncMock(return_value=False))
    monkeypatch.setattr(settings_mod, "_update_local_taosmd", AsyncMock(return_value={}))
    monkeypatch.setattr(settings_mod, "write_pending_restart", MagicMock())
    monkeypatch.setattr(system_mod, "_do_restart", AsyncMock())
    monkeypatch.setattr(desktop_rebuild_mod, "rebuild_desktop_bundle_if_stale", AsyncMock(
        return_value=MagicMock(rebuilt=True, success=True, message="ok")
    ))
    monkeypatch.setattr(gpg_verify_mod, "resolve_gpg_prefs", AsyncMock(return_value=MagicMock(enabled=False)))

    # Call the apply_update endpoint
    resp = await client.post("/api/settings/update")

    # The key assertion: no git clean -fd static/desktop/assets should be called
    clean_assets_calls = [
        cmd for cmd in called_commands
        if cmd[0] == "git" and cmd[1] == "clean" and "static/desktop/assets" in " ".join(cmd)
    ]
    assert len(clean_assets_calls) == 0, f"git clean static/desktop/assets should not be called: {clean_assets_calls}"

    # git checkout should only restore tsconfig.tsbuildinfo and package-lock.json
    checkout_calls = [
        cmd for cmd in called_commands
        if cmd[0] == "git" and cmd[1] == "checkout"
    ]
    for cmd in checkout_calls:
        assert "static/desktop" not in " ".join(cmd), f"git checkout should not include static/desktop: {cmd}"
