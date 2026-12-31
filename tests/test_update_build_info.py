"""Build identity in update-check (same version, different builds)."""
import asyncio
import subprocess
from types import SimpleNamespace

import tinyagentos.routes.settings as s


def _g(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _sha(cwd, ref="HEAD"):
    return subprocess.run(["git", "rev-parse", ref], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _repo(tmp_path):
    """A clone with one commit behind its origin on the same version."""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    seed.mkdir()
    _g(seed, "init", "-q")
    _g(seed, "config", "user.email", "t@t")
    _g(seed, "config", "user.name", "t")
    _g(seed, "checkout", "-q", "-b", "dev")
    (seed / "tinyagentos").mkdir()
    (seed / "tinyagentos" / "__init__.py").write_text('__version__ = "1.0.0-beta.59"\n')
    _g(seed, "add", ".")
    _g(seed, "commit", "-qm", "base")
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--branch", "dev", str(origin), str(clone)], check=True)
    _g(clone, "config", "user.email", "t@t")
    _g(clone, "config", "user.name", "t")

    # A newer commit lands on origin: same version number, different build.
    (seed / "tinyagentos" / "x.py").write_text("x = 1\n")
    _g(seed, "add", ".")
    _g(seed, "commit", "-qm", "change")
    subprocess.run(["git", "push", str(origin), "dev:dev"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # The clone fetches so origin/dev is known, but HEAD stays behind.
    _g(clone, "fetch", "origin", "dev")
    return clone


def _call(project_dir, monkeypatch, *, has_updates=True, diverged=False):
    fake_pkg = project_dir / "pkg" / "routes"
    fake_pkg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(s, "__file__", str(fake_pkg / "settings.py"))

    async def fake_resolve(store, project_dir):
        return "dev"

    monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve)
    monkeypatch.setattr("tinyagentos.update_preflight.check_preflight", lambda *a, **k: [])

    async def fake_ahead(project_dir, local_sha, remote_sha):
        return has_updates

    async def fake_docs(project_dir, local_sha, remote_sha):
        return False

    async def fake_diverged(project_dir, local_sha, remote_sha):
        return diverged

    monkeypatch.setattr("tinyagentos.auto_update.remote_is_strictly_ahead", fake_ahead)
    monkeypatch.setattr("tinyagentos.auto_update.changes_are_docs_only", fake_docs)
    monkeypatch.setattr("tinyagentos.auto_update.branch_is_diverged", fake_diverged)

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        desktop_settings=SimpleNamespace())))
    return asyncio.run(s.check_for_updates(request))


def test_same_version_different_builds(tmp_path, monkeypatch):
    clone = _repo(tmp_path)
    res = _call(clone, monkeypatch, has_updates=True)

    cur = res["current_build"]
    new = res["new_build"]
    assert cur is not None
    assert new is not None
    assert cur["commit"] == _sha(clone, "HEAD")[:9]
    assert new["commit"] == _sha(clone, "origin/dev")[:9]
    assert cur["commit"] != new["commit"]
    # ISO UTC commit times
    assert cur["date"].endswith("+00:00") or cur["date"].endswith("Z")
    assert new["date"].endswith("+00:00") or new["date"].endswith("Z")
    assert cur["date"] != new["date"] or cur["commit"] != new["commit"]
    assert new["changes"] == 1
    # old fields still present
    assert res["current_version"] == __version__
    assert res["has_updates"] is True


def test_the_builds_are_those_of_the_commits_that_were_compared(tmp_path, monkeypatch):
    """Another update moves HEAD while this check runs: it still tells of the commit it read."""
    import tinyagentos.routes.settings as s
    clone = _repo(tmp_path)
    before, real = _sha(clone, "HEAD"), s.build_info

    async def moved_first(folder, ref, since=None):
        _g(clone, "reset", "-q", "--hard", "origin/dev")
        return await real(folder, ref, since)

    monkeypatch.setattr(s, "build_info", moved_first)
    res = _call(clone, monkeypatch, has_updates=True)
    assert res["current_build"]["commit"] == before[:9]
    assert res["new_build"]["commit"] == _sha(clone, "origin/dev")[:9]
    assert res["new_build"]["changes"] == 1


def test_build_dates_are_utc_even_for_offset_commits(tmp_path, monkeypatch):
    """A commit stored with a non-UTC offset must be reported as UTC."""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    seed.mkdir()
    _g(seed, "init", "-q")
    _g(seed, "config", "user.email", "t@t")
    _g(seed, "config", "user.name", "t")
    _g(seed, "checkout", "-q", "-b", "dev")
    (seed / "tinyagentos").mkdir()
    (seed / "tinyagentos" / "__init__.py").write_text('__version__ = "1.0.0-beta.59"\n')
    _g(seed, "add", ".")
    # Commit with an explicit -0500 offset.
    env = dict(**__import__("os").environ)
    env["GIT_AUTHOR_DATE"] = "2026-12-29T18:50:00-05:00"
    env["GIT_COMMITTER_DATE"] = "2026-12-29T18:50:00-05:00"
    subprocess.run(["git", "commit", "-qm", "base"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--branch", "dev", str(origin), str(clone)], check=True)
    _g(clone, "config", "user.email", "t@t")
    _g(clone, "config", "user.name", "t")

    (seed / "tinyagentos" / "x.py").write_text("x = 1\n")
    _g(seed, "add", ".")
    env2 = dict(**__import__("os").environ)
    env2["GIT_AUTHOR_DATE"] = "2026-12-30T06:32:00-05:00"
    env2["GIT_COMMITTER_DATE"] = "2026-12-30T06:32:00-05:00"
    subprocess.run(["git", "commit", "-qm", "change"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env2)
    subprocess.run(["git", "push", str(origin), "dev:dev"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _g(clone, "fetch", "origin", "dev")

    res = _call(clone, monkeypatch, has_updates=True)
    cur = res["current_build"]
    new = res["new_build"]
    assert cur is not None and new is not None
    assert cur["date"] in ("2026-12-29T23:50:00+00:00", "2026-12-29T23:50:00Z")
    assert new["date"] in ("2026-12-30T11:32:00+00:00", "2026-12-30T11:32:00Z")


def test_no_git_checkout_gives_null_builds_no_error(tmp_path, monkeypatch):
    # A plain directory, not a git checkout.
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "pkg" / "routes").mkdir(parents=True)
    monkeypatch.setattr(s, "__file__", str(plain / "pkg" / "routes" / "settings.py"))

    async def fake_resolve(store, project_dir):
        return "dev"

    async def fake_fetch(project_dir, branch):
        return 1, "not a git repo"

    monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve)
    monkeypatch.setattr("tinyagentos.update_preflight.check_preflight", lambda *a, **k: [])
    monkeypatch.setattr(s, "fetch_branch", fake_fetch)

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        desktop_settings=SimpleNamespace())))
    res = asyncio.run(s.check_for_updates(request))
    assert res["current_build"] is None
    assert res["new_build"] is None
    assert "fetch_error" in res

from tinyagentos import __version__
"""Build identity in update-check (same version, different builds)."""



def _g(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _sha(cwd, ref="HEAD"):
    return subprocess.run(["git", "rev-parse", ref], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _repo(tmp_path):
    """A clone with one commit behind its origin on the same version."""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    seed.mkdir()
    _g(seed, "init", "-q")
    _g(seed, "config", "user.email", "t@t")
    _g(seed, "config", "user.name", "t")
    _g(seed, "checkout", "-q", "-b", "dev")
    (seed / "tinyagentos").mkdir()
    (seed / "tinyagentos" / "__init__.py").write_text('__version__ = "1.0.0-beta.59"\n')
    _g(seed, "add", ".")
    _g(seed, "commit", "-qm", "base")
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--branch", "dev", str(origin), str(clone)], check=True)
    _g(clone, "config", "user.email", "t@t")
    _g(clone, "config", "user.name", "t")

    # A newer commit lands on origin: same version number, different build.
    (seed / "tinyagentos" / "x.py").write_text("x = 1\n")
    _g(seed, "add", ".")
    _g(seed, "commit", "-qm", "change")
    subprocess.run(["git", "push", str(origin), "dev:dev"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # The clone fetches so origin/dev is known, but HEAD stays behind.
    _g(clone, "fetch", "origin", "dev")
    return clone


def _call(project_dir, monkeypatch, *, has_updates=True, diverged=False):
    fake_pkg = project_dir / "pkg" / "routes"
    fake_pkg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(s, "__file__", str(fake_pkg / "settings.py"))

    async def fake_resolve(store, project_dir):
        return "dev"

    monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve)
    monkeypatch.setattr("tinyagentos.update_preflight.check_preflight", lambda *a, **k: [])

    async def fake_ahead(project_dir, local_sha, remote_sha):
        return has_updates

    async def fake_docs(project_dir, local_sha, remote_sha):
        return False

    async def fake_diverged(project_dir, local_sha, remote_sha):
        return diverged

    monkeypatch.setattr("tinyagentos.auto_update.remote_is_strictly_ahead", fake_ahead)
    monkeypatch.setattr("tinyagentos.auto_update.changes_are_docs_only", fake_docs)
    monkeypatch.setattr("tinyagentos.auto_update.branch_is_diverged", fake_diverged)

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        desktop_settings=SimpleNamespace())))
    return asyncio.run(s.check_for_updates(request))


def test_same_version_different_builds(tmp_path, monkeypatch):
    clone = _repo(tmp_path)
    res = _call(clone, monkeypatch, has_updates=True)

    cur = res["current_build"]
    new = res["new_build"]
    assert cur is not None
    assert new is not None
    assert cur["commit"] == _sha(clone, "HEAD")[:9]
    assert new["commit"] == _sha(clone, "origin/dev")[:9]
    assert cur["commit"] != new["commit"]
    # ISO UTC commit times
    assert cur["date"].endswith("+00:00") or cur["date"].endswith("Z")
    assert new["date"].endswith("+00:00") or new["date"].endswith("Z")
    assert cur["date"] != new["date"] or cur["commit"] != new["commit"]
    assert new["changes"] == 1
    # old fields still present
    assert res["current_version"] == __version__
    assert res["has_updates"] is True


def test_the_builds_are_those_of_the_commits_that_were_compared(tmp_path, monkeypatch):
    """Another update moves HEAD while this check runs: it still tells of the commit it read."""
    import tinyagentos.routes.settings as s
    clone = _repo(tmp_path)
    before, real = _sha(clone, "HEAD"), s.build_info

    async def moved_first(folder, ref, since=None):
        _g(clone, "reset", "-q", "--hard", "origin/dev")
        return await real(folder, ref, since)

    monkeypatch.setattr(s, "build_info", moved_first)
    res = _call(clone, monkeypatch, has_updates=True)
    assert res["current_build"]["commit"] == before[:9]
    assert res["new_build"]["commit"] == _sha(clone, "origin/dev")[:9]
    assert res["new_build"]["changes"] == 1


def test_build_dates_are_utc_even_for_offset_commits(tmp_path, monkeypatch):
    """A commit stored with a non-UTC offset must be reported as UTC."""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    seed.mkdir()
    _g(seed, "init", "-q")
    _g(seed, "config", "user.email", "t@t")
    _g(seed, "config", "user.name", "t")
    _g(seed, "checkout", "-q", "-b", "dev")
    (seed / "tinyagentos").mkdir()
    (seed / "tinyagentos" / "__init__.py").write_text('__version__ = "1.0.0-beta.59"\n')
    _g(seed, "add", ".")
    # Commit with an explicit -0500 offset.
    env = dict(**__import__("os").environ)
    env["GIT_AUTHOR_DATE"] = "2026-12-29T18:50:00-05:00"
    env["GIT_COMMITTER_DATE"] = "2026-12-29T18:50:00-05:00"
    subprocess.run(["git", "commit", "-qm", "base"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--branch", "dev", str(origin), str(clone)], check=True)
    _g(clone, "config", "user.email", "t@t")
    _g(clone, "config", "user.name", "t")

    (seed / "tinyagentos" / "x.py").write_text("x = 1\n")
    _g(seed, "add", ".")
    env2 = dict(**__import__("os").environ)
    env2["GIT_AUTHOR_DATE"] = "2026-12-30T06:32:00-05:00"
    env2["GIT_COMMITTER_DATE"] = "2026-12-30T06:32:00-05:00"
    subprocess.run(["git", "commit", "-qm", "change"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env2)
    subprocess.run(["git", "push", str(origin), "dev:dev"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _g(clone, "fetch", "origin", "dev")

    res = _call(clone, monkeypatch, has_updates=True)
    cur = res["current_build"]
    new = res["new_build"]
    assert cur is not None and new is not None
    assert cur["date"] in ("2026-12-29T23:50:00+00:00", "2026-12-29T23:50:00Z")
    assert new["date"] in ("2026-12-30T11:32:00+00:00", "2026-12-30T11:32:00Z")


def test_no_git_checkout_gives_null_builds_no_error(tmp_path, monkeypatch):
    # A plain directory, not a git checkout.
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "pkg" / "routes").mkdir(parents=True)
    monkeypatch.setattr(s, "__file__", str(plain / "pkg" / "routes" / "settings.py"))

    async def fake_resolve(store, project_dir):
        return "dev"

    async def fake_fetch(project_dir, branch):
        return 1, "not a git repo"

    monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve)
    monkeypatch.setattr("tinyagentos.update_preflight.check_preflight", lambda *a, **k: [])
    monkeypatch.setattr(s, "fetch_branch", fake_fetch)

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        desktop_settings=SimpleNamespace())))
    res = asyncio.run(s.check_for_updates(request))
    assert res["current_build"] is None
    assert res["new_build"] is None
    assert "fetch_error" in res
