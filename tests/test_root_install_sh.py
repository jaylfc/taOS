"""Tests for top-level install.sh release resolution and config creation (tsk-3xj45v)."""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import threading
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "install.sh"


class _FakeReleasesServer:
    """Minimal local HTTP server mocking GitHub's /releases/latest endpoint."""

    def __init__(
        self,
        status: int = 200,
        payload: dict | str | None = None,
        redirect_to: str | None = None,
    ):
        self.status = status
        self.payload = payload
        self.redirect_to = redirect_to
        self.requests: list[dict] = []
        outer = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append(
                    {
                        "path": self.path,
                        "authorization": self.headers.get("Authorization"),
                    }
                )
                if outer.redirect_to and self.path.endswith("/releases/latest"):
                    self.send_response(302)
                    self.send_header("Location", outer.redirect_to)
                    self.end_headers()
                    return
                if "/releases/tag/" in self.path:
                    body = b"ok"
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                body = (
                    outer.payload.encode("utf-8")
                    if isinstance(outer.payload, str)
                    else json.dumps(outer.payload or {}).encode("utf-8")
                )
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address
        return f"http://{host}:{port}/repos/jaylfc/taOS/releases/latest"

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._server.shutdown()
        self._server.server_close()


def _init_fake_taos_repo(base: Path) -> tuple[Path, str, str, str]:
    """Create a local git repo with 3 commits: old, tagged release, and newer HEAD."""
    repo = base / "remote-taos"
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "jaylfc",
        "GIT_AUTHOR_EMAIL": "jaylfc25@gmail.com",
        "GIT_COMMITTER_NAME": "jaylfc",
        "GIT_COMMITTER_EMAIL": "jaylfc25@gmail.com",
    }

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], env=env, text=True
        ).strip()

    git("init", "-b", "master")
    (repo / "data").mkdir()
    (repo / "data" / "config.yaml.example").write_text("port: 6969\nversion: old\n")
    git("add", ".")
    git("commit", "-m", "initial old commit")
    old_sha = git("rev-parse", "HEAD")

    (repo / "data" / "config.yaml.example").write_text("port: 6969\nversion: release\n")
    git("add", ".")
    git("commit", "-m", "release v9.9.9-test")
    release_sha = git("rev-parse", "HEAD")
    git("tag", "-a", "v9.9.9-test", "-m", "Release v9.9.9-test")

    (repo / "data" / "config.yaml.example").write_text("port: 6969\nversion: unreleased-head\n")
    git("add", ".")
    git("commit", "-m", "unreleased master head after tag")
    head_sha = git("rev-parse", "HEAD")

    return repo, old_sha, release_sha, head_sha


def _run_install_fn(snippet: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Source install.sh in library mode and execute a shell snippet."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("TAOS_") and k != "CATALOG_REPO"}
    env["TAOS_INSTALL_LIB_ONLY"] = "1"
    if extra_env:
        env.update(extra_env)
    cmd = f'set -euo pipefail; source "{INSTALL_SH}"; {snippet}'
    return subprocess.run(
        ["bash", "-c", cmd],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_install_sh_has_no_stale_pinned_commit_and_notes_install_server():
    """install.sh must not pin 66accad8b or keep the stale release-pin comment."""
    text = INSTALL_SH.read_text(encoding="utf-8")
    assert "66accad8b" not in text, "Stale hardcoded commit pin 66accad8b is still in install.sh"
    assert "Each release this script is updated" not in text
    assert "scripts/install-server.sh" in text
    assert 'cp "$INSTALL_DIR/data/config.yaml"' not in text


def test_resolves_latest_release_tag_without_token_and_checks_out_tag_commit(tmp_path: Path):
    """Default install resolves latest release via public API (no token) and checks out that tag's commit."""
    repo, _old_sha, release_sha, head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"

    with _FakeReleasesServer(status=200, payload={"tag_name": "v9.9.9-test"}) as srv:
        proc = _run_install_fn(
            'clone_and_checkout_taos "$INSTALL_DIR"',
            extra_env={
                "TAOS_INSTALL_DIR": str(install_dir),
                "TAOS_REPO": str(repo),
                "TAOS_RELEASES_API_URL": srv.url,
            },
        )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert len(srv.requests) == 1
    assert srv.requests[0]["authorization"] is None
    checked_out = subprocess.check_output(
        ["git", "-C", str(install_dir), "rev-parse", "HEAD"], text=True
    ).strip()
    assert checked_out == release_sha
    assert checked_out != head_sha


def test_taos_install_commit_overrides_release_api(tmp_path: Path):
    """TAOS_INSTALL_COMMIT overrides release resolution without calling the API."""
    repo, old_sha, _release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"

    with _FakeReleasesServer(status=500, payload={"message": "boom"}) as srv:
        proc = _run_install_fn(
            'clone_and_checkout_taos "$INSTALL_DIR"',
            extra_env={
                "TAOS_INSTALL_DIR": str(install_dir),
                "TAOS_REPO": str(repo),
                "TAOS_RELEASES_API_URL": srv.url,
                "TAOS_INSTALL_COMMIT": old_sha,
            },
        )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert srv.requests == [], "Release API should not be queried when TAOS_INSTALL_COMMIT is set"
    checked_out = subprocess.check_output(
        ["git", "-C", str(install_dir), "rev-parse", "HEAD"], text=True
    ).strip()
    assert checked_out == old_sha


def test_release_api_failure_aborts_clearly_without_branch_fallback(tmp_path: Path):
    """When the releases API is down and TAOS_INSTALL_COMMIT is unset, fail clearly with no fallback."""
    repo, _old_sha, _release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"

    with _FakeReleasesServer(status=503, payload={"message": "service unavailable"}) as srv:
        proc = _run_install_fn(
            'clone_and_checkout_taos "$INSTALL_DIR"',
            extra_env={
                "TAOS_INSTALL_DIR": str(install_dir),
                "TAOS_REPO": str(repo),
                "TAOS_RELEASES_API_URL": srv.url,
            },
        )

    assert proc.returncode != 0
    assert "TAOS_INSTALL_COMMIT" in proc.stderr
    assert not install_dir.exists(), "Failed release resolution must not leave a cloned branch HEAD"


def test_ensure_config_creates_from_example_when_absent(tmp_path: Path):
    """config.yaml is created from data/config.yaml.example when absent."""
    install_dir = tmp_path / "opt-taos"
    (install_dir / "data").mkdir(parents=True)
    example = "port: 6969\n# default example\n"
    (install_dir / "data" / "config.yaml.example").write_text(example)
    data_dir = tmp_path / "data-dir"

    proc = _run_install_fn(
        'ensure_taos_config "$INSTALL_DIR" "$DATA_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_DATA_DIR": str(data_dir),
        },
    )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    cfg = data_dir / "config.yaml"
    assert cfg.is_file()
    assert cfg.read_text() == example


def test_ensure_config_does_not_overwrite_existing_config(tmp_path: Path):
    """Existing data/config.yaml must never be overwritten."""
    install_dir = tmp_path / "opt-taos"
    (install_dir / "data").mkdir(parents=True)
    (install_dir / "data" / "config.yaml.example").write_text("port: 6969\n")
    data_dir = tmp_path / "data-dir"
    data_dir.mkdir(parents=True)
    existing = "port: 7777\ncustom: keep-me\n"
    (data_dir / "config.yaml").write_text(existing)

    proc = _run_install_fn(
        'ensure_taos_config "$INSTALL_DIR" "$DATA_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_DATA_DIR": str(data_dir),
        },
    )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert (data_dir / "config.yaml").read_text() == existing


def test_release_api_empty_tag_name_aborts_clearly(tmp_path: Path):
    """A 200 response missing tag_name must fail clearly and never clone branch HEAD."""
    repo, _old_sha, _release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"

    with _FakeReleasesServer(status=200, payload={}) as srv:
        proc = _run_install_fn(
            'clone_and_checkout_taos "$INSTALL_DIR"',
            extra_env={
                "TAOS_INSTALL_DIR": str(install_dir),
                "TAOS_REPO": str(repo),
                "TAOS_RELEASES_API_URL": srv.url,
            },
        )

    assert proc.returncode != 0
    assert "TAOS_INSTALL_COMMIT" in proc.stderr
    assert not install_dir.exists()


def test_ensure_config_fails_clearly_when_template_missing(tmp_path: Path):
    """Missing both config.yaml.example and config.yaml fails clearly."""
    install_dir = tmp_path / "opt-taos"
    (install_dir / "data").mkdir(parents=True)
    data_dir = tmp_path / "data-dir"

    proc = _run_install_fn(
        'ensure_taos_config "$INSTALL_DIR" "$DATA_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_DATA_DIR": str(data_dir),
        },
    )

    assert proc.returncode != 0
    assert "config.yaml.example" in proc.stderr


def test_api_403_rate_limit_falls_back_to_web_release_redirect(tmp_path: Path):
    """When GitHub API returns 403 rate limit, resolve via /releases/latest redirect (no token)."""
    repo, _old_sha, release_sha, head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"

    with (
        _FakeReleasesServer(status=403, payload={"message": "API rate limit exceeded"}) as api_srv,
        _FakeReleasesServer(redirect_to="/jaylfc/taOS/releases/tag/v9.9.9-test") as web_srv,
    ):
        proc = _run_install_fn(
            'clone_and_checkout_taos "$INSTALL_DIR"',
            extra_env={
                "TAOS_INSTALL_DIR": str(install_dir),
                "TAOS_REPO": str(repo),
                "TAOS_RELEASES_API_URL": api_srv.url,
                "TAOS_RELEASES_WEB_URL": web_srv.url,
            },
        )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    checked_out = subprocess.check_output(
        ["git", "-C", str(install_dir), "rev-parse", "HEAD"], text=True
    ).strip()
    assert checked_out == release_sha
    assert checked_out != head_sha


def test_install_sh_bash_syntax_valid():
    """install.sh parses cleanly under bash -n."""
    proc = subprocess.run(
        ["bash", "-n", str(INSTALL_SH)], check=False, capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr


def test_failed_clone_never_deletes_an_existing_install_dir(tmp_path: Path):
    """A fresh-install clone runs whenever $INSTALL_DIR/.git is missing, so the
    directory may already exist (e.g. only data/ left from an earlier install).
    git clone refuses a non-empty directory; that failure must never delete it."""
    repo, _old_sha, release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"
    (install_dir / "data").mkdir(parents=True)
    keep = install_dir / "data" / "keep.db"
    keep.write_text("user data")

    proc = _run_install_fn(
        'clone_and_checkout_taos "$INSTALL_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_REPO": str(repo),
            "TAOS_INSTALL_COMMIT": release_sha,
        },
    )

    assert proc.returncode != 0
    assert keep.read_text() == "user data", "a failed clone deleted the existing install directory"


def test_failed_checkout_removes_only_the_directory_the_clone_created(tmp_path: Path):
    """When the clone created the directory and the checkout then fails, the
    half-made clone is removed (the old behaviour), so a retry starts clean."""
    repo, _old_sha, _release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"

    proc = _run_install_fn(
        'clone_and_checkout_taos "$INSTALL_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_REPO": str(repo),
            "TAOS_INSTALL_COMMIT": "0" * 40,
        },
    )

    assert proc.returncode != 0
    assert not install_dir.exists()


def test_failed_checkout_in_a_preexisting_empty_dir_leaves_no_git_behind(tmp_path: Path):
    """An install dir that existed empty is kept, but a failed checkout must not
    leave .git in it: a rerun would take the update path and install master."""
    repo, _old_sha, _release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"
    install_dir.mkdir()

    proc = _run_install_fn(
        'clone_and_checkout_taos "$INSTALL_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_REPO": str(repo),
            "TAOS_INSTALL_COMMIT": "0" * 40,
        },
    )

    assert proc.returncode != 0
    assert install_dir.is_dir(), "a pre-existing empty install dir must be kept"
    assert list(install_dir.iterdir()) == [], "a failed checkout left files (.git) behind"


def test_populated_non_git_install_dir_is_refused_before_cloning(tmp_path: Path):
    """A populated directory without .git is refused with a clear message, untouched."""
    repo, _old_sha, release_sha, _head_sha = _init_fake_taos_repo(tmp_path)
    install_dir = tmp_path / "opt-taos"
    (install_dir / "data").mkdir(parents=True)
    (install_dir / "data" / "keep.db").write_text("user data")

    proc = _run_install_fn(
        'clone_and_checkout_taos "$INSTALL_DIR"',
        extra_env={
            "TAOS_INSTALL_DIR": str(install_dir),
            "TAOS_REPO": str(repo),
            "TAOS_INSTALL_COMMIT": release_sha,
        },
    )

    assert proc.returncode != 0
    assert "not empty" in proc.stderr
    assert (install_dir / "data" / "keep.db").read_text() == "user data"
    assert not (install_dir / ".git").exists()


def test_service_unit_passes_the_data_dir():
    """The generated systemd unit must carry TAOS_DATA_DIR, or a custom data dir is ignored."""
    text = INSTALL_SH.read_text(encoding="utf-8")
    assert "Environment=TAOS_DATA_DIR=$DATA_DIR" in text
