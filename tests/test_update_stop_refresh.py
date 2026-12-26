"""The update refreshes the root-owned graceful-stop files through the root
maintenance runner (tsk-yu7gbt).

A service user cannot write /usr/local/bin or /etc/systemd. Before this card
the update tried the direct write, got Permission denied, and the refresh
never happened: the stop script and the no-drain drop-in stayed old forever
on a live controller. The fix hands the refresh to the root maintenance
runner (scripts/taos-maint + maint/steps/stop-artifacts-refresh.sh), which is
the only thing on the machine that can write those files.

Everything here goes through the real route (the conftest `client` fixture).
Only the boundaries are faked: the target tree is a temp dir made root-owned
(chmod 0555) so the direct write cannot succeed, the maint runner is a stub,
and systemctl is a recorder. Nothing runs on a live machine and no real root
write happens.

RED on origin/dev: the direct write fails with Permission denied and the route
reports the failure instead of handing off to the runner.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import tinyagentos.maint as maint_mod
import tinyagentos.routes.settings as settings_mod

PROJECT = Path(settings_mod.__file__).resolve().parents[2]
STEP = PROJECT / "maint" / "steps" / "stop-artifacts-refresh.sh"


@pytest.fixture(autouse=True)
def _root_owned_target_tree(tmp_path, monkeypatch):
    """A target tree the service user cannot write: an installed unit and an
    OLD stop script exist, then the directories are made read-only (chmod
    0555) so any write raises PermissionError. This is the live-controller
    shape: /usr/local/bin and /etc/systemd are root-owned, the controller runs
    as taos, and the installed stop script is at the old version."""
    root = tmp_path / "install"
    etc_systemd = root / "etc" / "systemd" / "system"
    usr_local_bin = root / "usr" / "local" / "bin"
    etc_systemd.mkdir(parents=True)
    usr_local_bin.mkdir(parents=True)
    unit = etc_systemd / "tinyagentos.service"
    script = usr_local_bin / "taos-graceful-stop"
    # A unit of ours that points at this checkout, with the old drain ExecStop.
    unit.write_text(
        "[Unit]\nDescription=TinyAgentOS Controller\n\n"
        "[Service]\n"
        f"WorkingDirectory={PROJECT}\n"
        f"ExecStart={PROJECT}/.venv/bin/python -m tinyagentos\n"
        "ExecStop=/usr/local/bin/taos-graceful-stop\n\n"
        "[Install]\nWantedBy=multi-user.target\n"
    )
    # An OLD stop script (differs from the shipped one) so a refresh is needed.
    script.write_text("#!/bin/bash\n# old: drains on every stop\nexit 0\n")
    script.chmod(0o755)
    monkeypatch.setattr(settings_mod, "_SYSTEM_UNIT", unit)
    monkeypatch.setattr(settings_mod, "_SYSTEM_STOP_SCRIPT", script)
    monkeypatch.setattr(settings_mod, "_user_unit", lambda: root / "home" / ".config" / "systemd" / "user" / "tinyagentos.service")
    monkeypatch.setattr(settings_mod, "_user_stop_script", lambda: root / "home" / ".local" / "bin" / "taos-graceful-stop")
    # Now make the dirs read-only so the refresh's write fails with PermissionError.
    etc_systemd.chmod(0o555)
    usr_local_bin.chmod(0o555)
    yield root
    etc_systemd.chmod(0o755)
    usr_local_bin.chmod(0o755)


class Systemctl:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    async def __call__(self, *args: str):
        self.calls.append(args)
        return 0, ""


@pytest.fixture
def systemctl(monkeypatch) -> Systemctl:
    rec = Systemctl()
    monkeypatch.setattr(settings_mod, "_systemctl", rec)
    return rec


@pytest.fixture
def runner_stub(monkeypatch):
    """The root maintenance runner: available, and it records every request
    file the update leaves for it. The real request writes to a system folder,
    so it is replaced here; without that it fails and nothing is queued."""
    requests: list[bool] = []

    def fake_availability():
        return {"mode": "ready", "reason": "runner installed"}

    async def fake_run_pending(*, wait: float = 900.0):
        return {"mode": "ready", "result": "applied", "detail": "", "steps": []}

    monkeypatch.setattr(maint_mod, "availability", fake_availability)
    monkeypatch.setattr(maint_mod, "run_pending", fake_run_pending)
    monkeypatch.setattr(maint_mod, "_request", lambda: requests.append(True))
    return requests


def _update_patches(restarts: list):
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    fake_proc.communicate = AsyncMock(return_value=(b"Already up to date.\n", b""))

    async def fake_restart(_app_state):
        restarts.append(True)

    return (
        patch("tinyagentos.routes.settings.asyncio.create_subprocess_exec", return_value=fake_proc),
        patch("tinyagentos.routes.settings._run_capture", new=AsyncMock(return_value=(0, "ok"))),
        patch("tinyagentos.routes.settings._stash_local_source_changes", new=AsyncMock(return_value=False)),
        patch("tinyagentos.routes.settings._update_local_taosmd", new=AsyncMock(return_value={})),
        patch(
            "tinyagentos.desktop_rebuild.rebuild_desktop_bundle_if_stale",
            new=AsyncMock(return_value=MagicMock(rebuilt=False, success=True, message="current")),
        ),
        patch("tinyagentos.routes.system._do_restart", new=fake_restart),
        patch("tinyagentos.routes.settings.write_pending_restart"),
        patch("tinyagentos.update_preflight.check_preflight", return_value=[]),
    )


@pytest.mark.asyncio
async def test_update_hands_off_to_the_root_runner_when_the_target_is_not_writable(
    client, systemctl, runner_stub
):
    """The card: the update must NOT report Permission denied when the target
    tree is root-owned. It hands the refresh to the root maintenance runner
    and says so. RED on origin/dev (reports Permission denied)."""
    restarts: list = []
    patches = _update_patches(restarts)
    for p in patches:
        p.start()
    try:
        r = await client.post("/api/settings/update", json={"channel": "dev", "force": True})
        assert r.status_code == 200, r.text
        body = r.json()
        text = (body.get("message", "") + " " + " ".join(str(p) for p in body.get("problems", []))).lower()
        assert "queued for the maintenance runner" in text, \
            f"expected the route to hand off to the maintenance runner, got: {body}"
        assert "permission denied" not in text, f"the raw write error is still shown: {body}"
        assert runner_stub, "the update did not ask the maintenance runner to refresh"
    finally:
        for p in reversed(patches):
            p.stop()


@pytest.mark.asyncio
async def test_update_says_so_when_the_request_cannot_be_written(
    client, systemctl, runner_stub, monkeypatch
):
    """The runner is there but the request file cannot be written: the answer
    must not say that the refresh is queued."""
    def refuse():
        raise OSError("request folder is not writable")

    monkeypatch.setattr(maint_mod, "_request", refuse)
    patches = _update_patches([])
    for p in patches:
        p.start()
    try:
        r = await client.post("/api/settings/update", json={"channel": "dev", "force": True})
        assert r.status_code == 200, r.text
        body = r.json()
        text = (body.get("message", "") + " " + " ".join(str(p) for p in body.get("problems", []))).lower()
        assert "could not ask the maintenance runner: request folder is not writable" in text, body
        assert "queued" not in text, f"nothing was queued, but the answer says so: {body}"
    finally:
        for p in reversed(patches):
            p.stop()


@pytest.mark.asyncio
async def test_update_reports_plainly_when_the_runner_is_absent(
    client, systemctl, monkeypatch
):
    """No root runner on the machine: the update says plainly that the stop
    files could not be refreshed and why. It does not claim success and it
    does not crash."""
    restarts: list = []
    patches = _update_patches(restarts)
    monkeypatch.setattr(maint_mod, "availability", lambda: {"mode": "setup-needed", "reason": "runner not installed"})
    requests: list[bool] = []
    monkeypatch.setattr(maint_mod, "_request", lambda: requests.append(True))
    for p in patches:
        p.start()
    try:
        r = await client.post("/api/settings/update", json={"channel": "dev", "force": True})
        assert r.status_code == 200, r.text
        body = r.json()
        text = (body.get("message", "") + " " + " ".join(str(p) for p in body.get("problems", []))).lower()
        assert "could not be refreshed: runner not installed" in text, \
            f"expected a plain note with the reason, got: {body}"
        assert "queued" not in text, f"nothing was queued, but the answer says so: {body}"
        assert requests == [], "the update asked a runner that is not there"
    finally:
        for p in reversed(patches):
            p.stop()


def test_stop_artifact_step_carries_no_install_tree_path():
    """The step file the runner executes as root must not read or execute
    anything from the install tree: it carries its own copies of the stop
    script and the drop-in. A root runner that sourced the install tree would
    execute the tree's code with root privileges."""
    assert STEP.is_file(), "the maintenance step file is missing"
    text = STEP.read_text(encoding="utf-8")
    for banned in ("/opt/taos", "{project_dir}", "$INSTALL_DIR"):
        assert banned not in text, f"the step file contains a banned install-tree path: {banned}"
    assert "install-server.sh" not in text, "the step must not call install-server.sh"


def test_dropin_derives_from_the_unit_not_a_fixed_file():
    """The drop-in the runner writes must be derived from the installed unit's
    ExecStop lines (clear ours, keep the operator's), not a fixed file that
    would clobber the operator's extra ExecStop lines."""
    assert STEP.is_file(), "the maintenance step file is missing"
    text = STEP.read_text(encoding="utf-8")
    assert "exec_stop" in text.lower() or "ExecStop" in text, \
        "the step does not derive the drop-in from the unit's ExecStop lines"


def test_embedded_stop_script_matches_the_shipped_script():
    """The step carries its own base64 copy of the stop script so the runner
    never reads the install tree. That copy must stay byte-for-byte identical
    to scripts/taos-graceful-stop.sh, or the two refresh paths (the controller's
    direct write and the runner's step) would fight over the installed file on
    every update."""
    assert STEP.is_file(), "the maintenance step file is missing"
    text = STEP.read_text(encoding="utf-8")
    m = re.search(r'STOP_SCRIPT_B64="([^"]+)"', text)
    assert m, "the step file has no STOP_SCRIPT_B64 assignment"
    embedded = base64.b64decode(m.group(1))
    shipped = (PROJECT / "scripts" / "taos-graceful-stop.sh").read_bytes()
    assert embedded == shipped, (
        "the step's embedded stop script differs from scripts/taos-graceful-stop.sh; "
        "re-encode the shipped script into STOP_SCRIPT_B64"
    )


# ---------------------------------------------------------------------------
# The step itself, run against a stubbed tree (no live machine, no root).
# ---------------------------------------------------------------------------

UNIT_WITH_OURS = (
    "[Service]\n"
    "User=taos\n"
    "ExecStop=/usr/local/bin/taos-graceful-stop\n"
    "ExecStop=/usr/local/bin/my-own-cleanup --quiet\n"
)
UNIT_WITHOUT_OURS = (
    "[Service]\n"
    "User=taos\n"
    "ExecStop=/usr/local/bin/my-own-cleanup\n"
)
DROPIN = "10-taos-no-drain-on-restart.conf"


class StepTree:
    """A stubbed install tree plus a systemctl recorder, for running the step
    through check | apply | verify | rollback without a live machine."""

    def __init__(self, tmp_path: Path, *, unit_text: str | None = UNIT_WITH_OURS) -> None:
        self.root = tmp_path / "tree"
        self.etc = self.root / "etc" / "systemd" / "system"
        self.bin = self.root / "usr" / "local" / "bin"
        self.state = tmp_path / "state"
        self.stub_bin = tmp_path / "stub-bin"
        self.log = tmp_path / "systemctl.log"
        for d in (self.etc, self.bin, self.state, self.stub_bin):
            d.mkdir(parents=True)
        self.unit = self.etc / "tinyagentos.service"
        if unit_text is not None:
            self.unit.write_text(unit_text)
            self.unit.chmod(0o644)
        self.script = self.bin / "taos-graceful-stop"
        self.dropin_dir = self.etc / "tinyagentos.service.d"
        self.dropin = self.dropin_dir / DROPIN
        self.backup_dir = self.state / "stop-artifacts-refresh"
        stub = self.stub_bin / "systemctl"
        stub.write_text(
            '#!/bin/bash\necho "systemctl $*" >> "' + str(self.log) + '"\nexit 0\n'
        )
        stub.chmod(0o755)

    def run(self, verb: str) -> subprocess.CompletedProcess:
        env = {
            "PATH": f"{self.stub_bin}:{os.environ['PATH']}",
            "HOME": str(self.root),
            "LC_ALL": "C",
            "TAOS_ROOT_PREFIX": str(self.root),
            "TAOS_SERVICE_USER": "taos",
            "TAOS_STATE_DIR": str(self.state),
        }
        return subprocess.run(
            ["bash", str(STEP), verb], env=env, capture_output=True, text=True, timeout=60
        )

    def systemctl_calls(self) -> list[str]:
        if not self.log.exists():
            return []
        return [line.strip() for line in self.log.read_text().splitlines() if line.strip()]


def test_step_has_no_user_scope(tmp_path):
    """Point 1 (MUST): the step is system-scope only. It runs as root; the
    service user owns ~/.local/bin and ~/.config/systemd/user and could swap a
    folder or file there for a link between commands, so root would write where
    that user chooses. And it is not needed: in user scope the controller can
    write these files itself."""
    text = STEP.read_text(encoding="utf-8")
    for banned in ("user_home", "user_unit", "user_script", "user_dropin_dir",
                   "systemctl --user", "getent"):
        assert banned not in text, f"the step still carries user scope: {banned}"


def test_step_leaves_a_linked_user_home_untouched(tmp_path):
    """Point 1's test: a home of the service user that holds a user unit, with
    ~/.local/bin a link to another folder. Run check, apply, verify, rollback;
    nothing under the home and nothing behind the link has changed."""
    tree = StepTree(tmp_path)
    home = tmp_path / "home"
    (home / ".config" / "systemd" / "user").mkdir(parents=True)
    (home / ".config" / "systemd" / "user" / "tinyagentos.service").write_text(
        "[Service]\nExecStop=/home/taos/.local/bin/taos-graceful-stop\n"
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "taos-graceful-stop").write_text("# do not touch\n")
    (home / ".local").mkdir()
    os.symlink(str(elsewhere), str(home / ".local" / "bin"))

    def snapshot() -> dict:
        entries = {}
        for base in (home, elsewhere):
            for path in sorted(base.rglob("*")):
                rel = path.relative_to(tmp_path).as_posix()
                if path.is_symlink():
                    entries[rel] = ("link", os.readlink(path))
                elif path.is_file():
                    entries[rel] = ("file", path.read_bytes(), oct(path.stat().st_mode))
                else:
                    entries[rel] = ("dir", oct(path.stat().st_mode))
        return entries

    before = snapshot()
    for verb in ("check", "apply", "verify", "rollback"):
        tree.run(verb)
    assert snapshot() == before, "the step touched the service user's home or the link target"


def test_step_backup_reset_between_applies(tmp_path):
    """Point 2: apply() starts from an empty backup dir. Two applies where the
    second changes only the drop-in, then a rollback: the stop script stays as
    it is (an older run's .bak must not be put back by a run that did not touch
    the script)."""
    tree = StepTree(tmp_path)
    tree.run("apply")
    script_after_first = tree.script.read_bytes()
    # Change only the drop-in by hand, then apply again: the script already
    # matches, so the step must not back it up again.
    tree.dropin.write_text("# hand-modified\n")
    tree.run("apply")
    assert tree.script.read_bytes() == script_after_first
    assert not (tree.backup_dir / "taos-graceful-stop.bak").exists(), (
        "the second apply backed up the stop script it did not change"
    )
    assert not (tree.backup_dir / "taos-graceful-stop.absent").exists()
    # Rollback restores only the drop-in; the script stays.
    tree.run("rollback")
    assert tree.script.read_bytes() == script_after_first


def test_step_check_flags_a_stale_dropin(tmp_path):
    """Point 3: the unit has no stop line of ours but our drop-in is still
    installed: check must say not current (apply retires it)."""
    tree = StepTree(tmp_path, unit_text=UNIT_WITHOUT_OURS)
    # A current stop script and a stale drop-in from an older release.
    tree.script.write_bytes((PROJECT / "scripts" / "taos-graceful-stop.sh").read_bytes())
    tree.script.chmod(0o755)
    tree.dropin_dir.mkdir(parents=True, exist_ok=True)
    tree.dropin.write_text("[Service]\nExecStop=\n")
    r = tree.run("check")
    assert r.returncode == 1, f"check must flag the stale drop-in, got: {r.stdout}"
    tree.run("apply")
    assert not tree.dropin.exists(), "apply must retire the stale drop-in"
    r = tree.run("check")
    assert r.returncode == 0, f"check must pass after the retire, got: {r.stdout}"


def test_step_reloads_only_when_something_changed(tmp_path):
    """Point 4: daemon-reload runs only when the step wrote or removed a file.
    A no-op apply (everything already current) must not reload."""
    tree = StepTree(tmp_path)
    tree.run("apply")
    assert tree.systemctl_calls() == ["systemctl daemon-reload"]
    tree.log.write_text("")
    r = tree.run("apply")   # everything current: nothing to do
    assert r.returncode == 0
    assert tree.systemctl_calls() == [], "a no-op apply must not reload systemd"
    tree.dropin.write_text("# hand-modified\n")
    tree.run("apply")
    assert tree.systemctl_calls() == ["systemctl daemon-reload"]


UNIT_WITH_CONTINUED_STOP = (
    "[Service]\n"
    "User=taos\n"
    "ExecStop=/usr/local/bin/taos-graceful-stop\n"
    "ExecStop=/usr/local/bin/my-own-cleanup \\\n"
    "# why it is quiet\n"
    "    --quiet\n"
    "Restart=always\n"
)


def test_a_stop_command_over_several_lines_is_kept_whole(tmp_path):
    """systemd joins a line that ends in a backslash with the next one (comment
    lines between them are skipped). The drop-in clears every ExecStop, so an
    operator's command must come back whole, from the step and from the
    controller's own direct write alike."""
    tree = StepTree(tmp_path, unit_text=UNIT_WITH_CONTINUED_STOP)
    assert tree.run("apply").returncode == 0
    written = tree.dropin.read_text()
    assert written.endswith(
        "ExecStop=\n"
        "ExecStop=/usr/local/bin/my-own-cleanup \\\n"
        "# why it is quiet\n"
        "    --quiet\n"
    ), written
    assert "Restart" not in written
    assert settings_mod._dropin_text(UNIT_WITH_CONTINUED_STOP) == written


def test_step_fails_when_systemd_does_not_reload(tmp_path):
    """Without the reload systemd keeps using the old drop-in, so the step must
    fail (the runner then rolls back) instead of being recorded as applied."""
    tree = StepTree(tmp_path)
    old = b"#!/bin/bash\n# old\n"
    tree.script.write_bytes(old)
    stub = tree.stub_bin / "systemctl"
    stub.write_text("#!/bin/bash\nexit 1\n")
    r = tree.run("apply")
    assert r.returncode != 0, r.stdout
    assert "daemon-reload failed" in r.stdout
    assert tree.run("rollback").returncode == 0
    assert tree.script.read_bytes() == old
    assert not tree.dropin.exists()


def test_a_half_written_backup_is_never_put_back(tmp_path):
    """The disk fills up while the backup is copied: apply fails before it
    replaced anything, and the rollback must not restore the cut-off copy."""
    tree = StepTree(tmp_path)
    old = b"#!/bin/bash\n# old script, long enough to be cut off\n"
    tree.script.write_bytes(old)
    stub = tree.stub_bin / "cp"
    stub.write_text('#!/bin/bash\nhead -c 5 "${@: -2:1}" > "${@: -1}"\nexit 1\n')
    stub.chmod(0o755)
    assert tree.run("apply").returncode != 0
    assert tree.script.read_bytes() == old, "apply replaced the script without a backup"
    stub.unlink()
    tree.run("rollback")
    assert tree.script.read_bytes() == old, "the rollback restored a cut-off backup"


def test_a_user_install_is_not_handed_to_the_root_runner(runner_stub):
    """The root step looks after the system unit only. A per-user install must
    keep its own error instead of being called queued."""
    problem = "could not write /home/someone/.local/bin/taos-graceful-stop: Permission denied"
    result = settings_mod.StopRefresh(scope="user", problems=[problem])
    maint_mod.handoff_blocked_refresh(result)
    assert result.problems == [problem]
    assert runner_stub == []


@pytest.mark.asyncio
async def test_a_bug_in_the_handoff_is_reported_and_does_not_stop_the_update(monkeypatch):
    async def blocked(_project_dir, _skip):
        return settings_mod.StopRefresh(scope="system", problems=["x: Permission denied"])

    def broken():
        raise ValueError("bad runner answer")

    monkeypatch.setattr(settings_mod, "_refresh_graceful_stop_artifacts", blocked)
    monkeypatch.setattr(maint_mod, "availability", broken)
    result = await settings_mod._refresh_stop_artifacts_for_update(PROJECT)
    assert "bad runner answer" in " ".join(result.problems)
