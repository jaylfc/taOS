import pytest
from tinyagentos.update_runner import UpdateResult


@pytest.fixture(autouse=True)
def _isolate_graceful_stop_install(tmp_path, monkeypatch):
    """The update path refreshes the installed graceful-stop script and
    systemd drop-in: point it at an empty temp tree so a test never reads or
    writes the machine's real /etc, /usr/local/bin or home."""
    import tinyagentos.routes.settings as settings_mod

    root = tmp_path / "isolated-install"
    monkeypatch.setattr(settings_mod, "_SYSTEM_UNIT", root / "etc" / "systemd" / "system" / "tinyagentos.service")
    monkeypatch.setattr(settings_mod, "_SYSTEM_STOP_SCRIPT", root / "usr" / "local" / "bin" / "taos-graceful-stop")
    monkeypatch.setattr(settings_mod, "_user_unit", lambda: root / "home" / ".config" / "systemd" / "user" / "tinyagentos.service")
    monkeypatch.setattr(settings_mod, "_user_stop_script", lambda: root / "home" / ".local" / "bin" / "taos-graceful-stop")


class TestBranchesRoute:
    @pytest.mark.asyncio
    async def test_branches_returns_list_and_current(self, client, monkeypatch):
        import tinyagentos.routes.settings as s

        async def fake_lsremote(project_dir):
            return ["master", "dev"]

        async def fake_current(store, project_dir):
            return "master"

        monkeypatch.setattr(s, "_remote_branches", fake_lsremote, raising=False)
        monkeypatch.setattr(s, "resolve_tracked_branch", fake_current, raising=False)

        r = await client.get("/api/settings/branches")
        assert r.status_code == 200
        body = r.json()
        assert set(body["branches"]) == {"master", "dev"}
        assert body["current"] == "master"


class TestUpdateChannelRoute:
    @pytest.mark.asyncio
    async def test_rejects_unknown_branch(self, client, monkeypatch):
        import tinyagentos.routes.settings as s

        async def fake_lsremote(project_dir):
            return ["master", "dev"]

        monkeypatch.setattr(s, "_remote_branches", fake_lsremote, raising=False)

        r = await client.post("/api/settings/update-channel", json={"branch": "nonexistent"})
        assert r.status_code == 404
        assert "no longer offered" in r.json()["error"]

    @pytest.mark.asyncio
    async def test_an_unreachable_origin_is_not_an_unknown_branch(self, client, monkeypatch):
        import tinyagentos.routes.settings as s

        async def refused(cmd, cwd=None, timeout=None):
            return 128, "fatal: unable to access"

        monkeypatch.setattr(s, "_run_capture", refused)
        r = await client.post("/api/settings/update-channel", json={"branch": "dev"})
        assert r.status_code == 502
        assert "Could not reach the update server" in r.json()["error"]
        listed = await client.get("/api/settings/branches")
        assert (listed.status_code, listed.json()["branches"]) == (200, [])

    @pytest.mark.asyncio
    async def test_rejects_flag_injection_branch(self, client, monkeypatch):
        import tinyagentos.routes.settings as s

        called = []

        async def fake_lsremote(project_dir):
            called.append(True)
            return ["master", "dev"]

        monkeypatch.setattr(s, "_remote_branches", fake_lsremote, raising=False)

        r = await client.post(
            "/api/settings/update-channel",
            json={"branch": "--upload-pack=touch /tmp/x"},
        )
        assert r.status_code == 400
        assert "invalid" in r.json()["error"]
        # Rejected by the format guard before we ever hit the remote.
        assert called == []

    @pytest.mark.asyncio
    async def test_noop_on_same_branch(self, client, monkeypatch):
        import tinyagentos.routes.settings as s

        switch_called = []

        async def fake_lsremote(project_dir):
            return ["master", "dev"]

        async def fake_resolve(store, project_dir):
            return "master"

        async def fake_switch(branch, project_dir, gpg_fingerprint=None, gpg_required=False):
            switch_called.append(branch)
            return UpdateResult(previous_sha="aaa", new_sha="bbb", recovery_tag="tag1", message="ok")

        monkeypatch.setattr(s, "_remote_branches", fake_lsremote, raising=False)
        monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve, raising=False)
        monkeypatch.setattr(s, "switch_to_branch", fake_switch, raising=False)

        r = await client.post("/api/settings/update-channel", json={"branch": "master"})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "unchanged"
        assert len(switch_called) == 0

    @pytest.mark.asyncio
    async def test_switch_failure_returns_4xx_not_500(self, client, app, monkeypatch, tmp_path):
        """tsk-oqv3ue: a git failure during switch must surface a plain-English
        4xx reason, never an opaque 500. Here the remote branch does not exist,
        which switch_to_branch reports as a not-found failure."""
        import tinyagentos.routes.settings as s

        ds = app.state.desktop_settings
        if ds._db is None:
            await ds.init()

        async def fake_lsremote(project_dir):
            return ["master", "dev"]

        async def fake_resolve(store, project_dir):
            return "master"

        def fake_snapshot(data_dir):
            p = tmp_path / "snap"; p.mkdir(); return p

        async def fake_switch(branch, project_dir, gpg_fingerprint=None, gpg_required=False):
            # The real switch_to_branch returns ok=False with a plain reason and
            # failure_kind="not_found" when the branch is not on the remote.
            return UpdateResult(
                previous_sha="aaa", new_sha="aaa", ok=False,
                failure_kind="not_found",
                message="Branch 'dev' was not found on the remote 'origin'.",
            )

        async def fake_pip_rebuild_restart(project_dir, target_sha):
            return 0, "", None

        monkeypatch.setattr(s, "_remote_branches", fake_lsremote, raising=False)
        monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve, raising=False)
        monkeypatch.setattr(s, "snapshot_data_dir", fake_snapshot, raising=False)
        monkeypatch.setattr(s, "switch_to_branch", fake_switch, raising=False)
        monkeypatch.setattr(s, "_pip_rebuild_restart", fake_pip_rebuild_restart, raising=False)

        r = await client.post("/api/settings/update-channel", json={"branch": "dev"})
        # A git failure is the user's branch/repo state, not a server fault:
        # 4xx with a readable reason, never 500.
        assert r.status_code == 404, f"expected 4xx for a failed switch, got {r.status_code}"
        body = r.json()
        assert "dev" in body["error"]
        assert "500" not in str(r.status_code)

        await ds.close()

    @pytest.mark.asyncio
    async def test_switches_and_saves_pref(self, client, app, monkeypatch, tmp_path):
        import tinyagentos.routes.settings as s

        # desktop_settings is not initialised by conftest (lifespan-only); do it here.
        ds = app.state.desktop_settings
        if ds._db is None:
            await ds.init()

        switch_args = []
        snapshot_args = []
        fake_snapshot_path = tmp_path / "pre-switch-test"
        fake_snapshot_path.mkdir()

        async def fake_lsremote(project_dir):
            return ["master", "dev"]

        async def fake_resolve(store, project_dir):
            return "master"

        def fake_snapshot(data_dir):
            snapshot_args.append(data_dir)
            return fake_snapshot_path

        async def fake_switch(branch, project_dir, gpg_fingerprint=None, gpg_required=False):
            switch_args.append(branch)
            return UpdateResult(previous_sha="aaa", new_sha="bbb", recovery_tag="tag1", message="ok")

        async def fake_pip_rebuild_restart(project_dir, target_sha):
            return 0, "", None

        monkeypatch.setattr(s, "_remote_branches", fake_lsremote, raising=False)
        monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve, raising=False)
        monkeypatch.setattr(s, "snapshot_data_dir", fake_snapshot, raising=False)
        monkeypatch.setattr(s, "switch_to_branch", fake_switch, raising=False)
        monkeypatch.setattr(s, "_pip_rebuild_restart", fake_pip_rebuild_restart, raising=False)

        r = await client.post("/api/settings/update-channel", json={"branch": "dev"})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "switching"
        assert body["branch"] == "dev"
        assert switch_args == ["dev"]
        assert len(snapshot_args) == 1

        # Verify the pref was persisted by reading it back from the store directly.
        saved = await ds.get_preference("user", "auto-update")
        assert saved is not None
        assert saved.get("tracked_branch") == "dev"

        await ds.close()


class TestUpdateCheckFollowsTrackedBranch:
    @pytest.mark.asyncio
    async def test_update_check_follows_tracked_branch_pref(self, client, monkeypatch):
        """check_for_updates must resolve the tracked branch and compare against
        origin/<that branch> — not a hard-coded master."""
        import asyncio as _asyncio

        import tinyagentos.routes.settings as s

        resolve_calls = []
        refs_seen = []
        captured_proc = None

        async def fake_resolve(store, project_dir):
            resolve_calls.append(True)
            return "my-feature"

        class _FakeProc:
            def __init__(self, out=b"", returncode=0):
                self._out = out
                self.returncode = returncode

            async def communicate(self):
                return self._out, b""

        async def fake_exec(*args, **kwargs):
            refs_seen.extend(a for a in args if isinstance(a, str))
            proc = _FakeProc(b"deadbeef\n")
            nonlocal captured_proc
            captured_proc = proc
            return proc

        async def fake_strictly_ahead(project_dir, local_sha, remote_sha):
            return False

        monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve, raising=False)
        monkeypatch.setattr(_asyncio, "create_subprocess_exec", fake_exec, raising=False)
        monkeypatch.setattr(
            "tinyagentos.auto_update.remote_is_strictly_ahead",
            fake_strictly_ahead,
            raising=False,
        )
        monkeypatch.setattr(
            "tinyagentos.update_preflight.check_preflight",
            lambda *a, **k: [],
            raising=False,
        )

        r = await client.get("/api/settings/update-check")
        assert r.status_code == 200
        assert resolve_calls, "check_for_updates did not resolve the tracked branch"
        assert captured_proc is not None, "fake_exec was never called"
        assert captured_proc.returncode == 0
        # The resolved branch must reach the git ref comparison.
        assert "origin/my-feature" in refs_seen
        # The fetch goes through fetch_branch, an explicit refspec that moves
        # refs/remotes/origin/<branch> on every clone shape, so the bare branch
        # name appears inside the refspec, not as a bare argument.
        assert "+refs/heads/my-feature:refs/remotes/origin/my-feature" in refs_seen
