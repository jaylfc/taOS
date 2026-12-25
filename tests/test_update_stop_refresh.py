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
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import tinyagentos.maint as maint_mod
import tinyagentos.routes.settings as settings_mod

PROJECT = Path(settings_mod.__file__).resolve().parents[2]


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
    """The root maintenance runner: available, and it records that it was
    asked to refresh the stop artifacts."""
    called: list[dict] = []

    def fake_availability():
        return {"mode": "ready", "reason": "runner installed"}

    async def fake_run_pending(*, wait: float = 900.0):
        called.append({"wait": wait})
        return {"mode": "ready", "result": "applied", "detail": "", "steps": []}

    monkeypatch.setattr(maint_mod, "availability", fake_availability)
    monkeypatch.setattr(maint_mod, "run_pending", fake_run_pending)
    return called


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
        assert "maintenance runner" in text, \
            f"expected the route to hand off to the maintenance runner, got: {body}"
        assert runner_stub, "the update did not ask the maintenance runner to refresh"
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
    for p in patches:
        p.start()
    try:
        r = await client.post("/api/settings/update", json={"channel": "dev", "force": True})
        assert r.status_code == 200, r.text
        body = r.json()
        text = (body.get("message", "") + " " + " ".join(str(p) for p in body.get("problems", []))).lower()
        assert "maintenance runner" in text or "install-server" in text or "root" in text, \
            f"expected a plain note about the runner, got: {body}"
    finally:
        for p in reversed(patches):
            p.stop()


def test_stop_artifact_step_carries_no_install_tree_path():
    """The step file the runner executes as root must not read or execute
    anything from the install tree: it carries its own copies of the stop
    script and the drop-in. A root runner that sourced the install tree would
    execute the tree's code with root privileges."""
    step = PROJECT / "maint" / "steps" / "stop-artifacts-refresh.sh"
    assert step.is_file(), "the maintenance step file is missing"
    text = step.read_text(encoding="utf-8")
    for banned in ("/opt/taos", "{project_dir}", "$INSTALL_DIR"):
        assert banned not in text, f"the step file contains a banned install-tree path: {banned}"
    assert "install-server.sh" not in text, "the step must not call install-server.sh"


def test_dropin_derives_from_the_unit_not_a_fixed_file():
    """The drop-in the runner writes must be derived from the installed unit's
    ExecStop lines (clear ours, keep the operator's), not a fixed file that
    would clobber the operator's extra ExecStop lines."""
    step = PROJECT / "maint" / "steps" / "stop-artifacts-refresh.sh"
    assert step.is_file(), "the maintenance step file is missing"
    text = step.read_text(encoding="utf-8")
    assert "exec_stop" in text.lower() or "ExecStop" in text, \
        "the step does not derive the drop-in from the unit's ExecStop lines"


def test_embedded_stop_script_matches_the_shipped_script():
    """The step carries its own base64 copy of the stop script so the runner
    never reads the install tree. That copy must stay byte-for-byte identical
    to scripts/taos-graceful-stop.sh, or the two refresh paths (the controller's
    direct write and the runner's step) would fight over the installed file on
    every update."""
    step = PROJECT / "maint" / "steps" / "stop-artifacts-refresh.sh"
    text = step.read_text(encoding="utf-8")
    m = re.search(r'STOP_SCRIPT_B64="([^"]+)"', text)
    assert m, "the step file has no STOP_SCRIPT_B64 assignment"
    embedded = base64.b64decode(m.group(1))
    shipped = (PROJECT / "scripts" / "taos-graceful-stop.sh").read_bytes()
    assert embedded == shipped, (
        "the step's embedded stop script differs from scripts/taos-graceful-stop.sh; "
        "re-encode the shipped script into STOP_SCRIPT_B64"
    )
