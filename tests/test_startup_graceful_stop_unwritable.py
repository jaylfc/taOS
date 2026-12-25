"""Startup must not try to rewrite system stop files it cannot write.

The service user cannot write /usr/local/bin or /etc. The refresh belongs to
the privileged install (scripts/install-server.sh) or, when the root
maintenance runner is installed, to the next update. This drives the real app
lifespan.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
import yaml

import tinyagentos.maint as maint_mod
import tinyagentos.routes.settings as settings_mod
from tinyagentos.app import PROJECT_DIR, create_app

OLD_SCRIPT = b"#!/bin/bash\n# old stop script\n"


def _startup_data_dir(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "config.yaml").write_text(
        yaml.safe_dump({"server": {"host": "127.0.0.1", "port": 6969}})
    )
    return data_dir


@pytest.fixture
def runner_ready(monkeypatch):
    """The root maintenance runner is installed: the next update WILL refresh
    the stop files through it."""
    monkeypatch.setattr(
        maint_mod, "availability", lambda: {"mode": "ready", "reason": "runner installed"}
    )


@pytest.fixture
def runner_missing(monkeypatch):
    """No root maintenance runner: the next update cannot refresh the files
    either, and the old install-server.sh advice stands."""
    monkeypatch.setattr(
        maint_mod, "availability",
        lambda: {"mode": "setup-needed", "reason": "runner not installed"},
    )


@pytest.mark.asyncio
async def test_unwritable_stop_refresh_logs_once_and_does_not_raise(
    tmp_path, monkeypatch, caplog, runner_ready,
):
    root = tmp_path / "isolated-install"
    unit = root / "etc" / "systemd" / "system" / "tinyagentos.service"
    script = root / "usr" / "local" / "bin" / "taos-graceful-stop"
    unit.parent.mkdir(parents=True)
    script.parent.mkdir(parents=True)
    unit.write_text(
        "[Service]\n"
        f"WorkingDirectory={PROJECT_DIR}\n"
        f"ExecStart={PROJECT_DIR}/.venv/bin/python -m tinyagentos\n"
        "ExecStop=/usr/local/bin/taos-graceful-stop\n"
    )
    script.write_bytes(OLD_SCRIPT)
    monkeypatch.setattr(settings_mod, "_SYSTEM_UNIT", unit)
    monkeypatch.setattr(settings_mod, "_SYSTEM_STOP_SCRIPT", script)

    async def _no_systemctl(*args):
        raise AssertionError(f"systemctl must not run at startup without write access: {args}")

    monkeypatch.setattr(settings_mod, "_systemctl", _no_systemctl)
    script.parent.chmod(0o555)
    unit.parent.chmod(0o555)
    caplog.set_level(logging.INFO)
    try:
        app = create_app(data_dir=_startup_data_dir(tmp_path))
        async with app.router.lifespan_context(app):
            records = [
                r for r in caplog.records if "graceful-stop" in r.getMessage()
            ]
            assert len(records) == 1, [r.getMessage() for r in records]
            text = records[0].getMessage()
            assert "maintenance runner" in text
            assert "/api/settings/update" not in text
            assert "Permission denied" not in text
            assert records[0].exc_info is None
            assert records[0].levelno < logging.ERROR
            assert app.state.graceful_stop_refresh["problems"] == []
            assert script.read_bytes() == OLD_SCRIPT
    finally:
        script.parent.chmod(0o755)
        unit.parent.chmod(0o755)


def _write_installed(tmp_path, monkeypatch, *, script=OLD_SCRIPT, dropin_text=None):
    root = tmp_path / "isolated-install"
    unit = root / "etc" / "systemd" / "system" / "tinyagentos.service"
    script_path = root / "usr" / "local" / "bin" / "taos-graceful-stop"
    unit.parent.mkdir(parents=True, exist_ok=True)
    script_path.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text(
        "[Service]\n"
        f"WorkingDirectory={PROJECT_DIR}\n"
        f"ExecStart={PROJECT_DIR}/.venv/bin/python -m tinyagentos\n"
        "ExecStop=/usr/local/bin/taos-graceful-stop\n"
    )
    script_path.write_bytes(script)
    monkeypatch.setattr(settings_mod, "_SYSTEM_UNIT", unit)
    monkeypatch.setattr(settings_mod, "_SYSTEM_STOP_SCRIPT", script_path)
    if dropin_text is not None:
        dropin = unit.parent / (unit.name + ".d") / settings_mod._DROPIN_NAME
        dropin.parent.mkdir(parents=True, exist_ok=True)
        dropin.write_text(dropin_text)
    return root, unit, script_path


@pytest.mark.asyncio
async def test_up_to_date_files_in_read_only_dirs_no_log_no_notification(tmp_path, monkeypatch, caplog):
    """Up-to-date installed files: no write, no log, no notification."""
    shipped = (PROJECT_DIR / "scripts" / "taos-graceful-stop.sh").read_bytes()
    root, unit, script = _write_installed(tmp_path, monkeypatch, script=shipped)
    from tinyagentos.routes.settings import _dropin_text
    dropin = unit.parent / (unit.name + ".d") / settings_mod._DROPIN_NAME
    dropin.parent.mkdir(parents=True, exist_ok=True)
    dropin.write_text(_dropin_text(unit.read_text()))

    async def _no_systemctl(*args):
        raise AssertionError(f"systemctl must not run when nothing changed: {args}")

    monkeypatch.setattr(settings_mod, "_systemctl", _no_systemctl)
    script.parent.chmod(0o555)
    dropin.parent.chmod(0o555)
    unit.parent.chmod(0o555)

    notifications = []
    class DummyNotifications:
        async def add(self, **kw):
            notifications.append(kw)

    caplog.set_level(logging.INFO)
    try:
        from tinyagentos.startup_graceful_stop import refresh_installed_stop_files
        result = await refresh_installed_stop_files(PROJECT_DIR, notifications=DummyNotifications())
        records = [r for r in caplog.records if "graceful-stop" in r.getMessage().lower()]
        assert records == []
        assert notifications == []
        assert result["problems"] == []
        assert result["changed"] == []
    finally:
        script.parent.chmod(0o755)
        dropin.parent.chmod(0o755)
        unit.parent.chmod(0o755)


@pytest.mark.asyncio
async def test_outdated_files_in_read_only_dirs_log_once_and_notify(tmp_path, monkeypatch, caplog, runner_ready):
    """Outdated installed files that cannot be written, runner installed: one
    log line and one notification saying the next update refreshes them
    through the maintenance runner."""
    root, unit, script = _write_installed(tmp_path, monkeypatch, script=OLD_SCRIPT)

    async def _no_systemctl(*args):
        raise AssertionError(f"systemctl must not run without write access: {args}")

    monkeypatch.setattr(settings_mod, "_systemctl", _no_systemctl)
    script.parent.chmod(0o555)
    unit.parent.chmod(0o555)

    notifications = []
    class DummyNotifications:
        async def add(self, **kw):
            notifications.append(kw)

    caplog.set_level(logging.INFO)
    try:
        from tinyagentos.startup_graceful_stop import refresh_installed_stop_files
        await refresh_installed_stop_files(PROJECT_DIR, notifications=DummyNotifications())
        records = [r for r in caplog.records if "graceful-stop" in r.getMessage().lower()]
        assert len(records) == 1
        msg = records[0].getMessage()
        assert "maintenance runner" in msg
        assert "next update refreshes" in msg
        assert "install-server.sh" not in msg
        assert "/api/settings/update" not in msg
        assert len(notifications) == 1
        note = notifications[0]
        combined = (note.get("title") or "") + " " + (note.get("message") or "")
        assert "maintenance runner" in combined.lower()
        assert "next update refreshes" in combined.lower()
        assert "install-server.sh" not in combined
        assert "/api/settings/update" not in combined
        assert script.read_bytes() == OLD_SCRIPT
    finally:
        script.parent.chmod(0o755)
        unit.parent.chmod(0o755)


@pytest.mark.asyncio
async def test_writable_dropin_in_read_only_dir_is_refreshed(tmp_path, monkeypatch, caplog):
    """Existing writable drop-in in read-only dir should be refreshed."""
    shipped = (PROJECT_DIR / "scripts" / "taos-graceful-stop.sh").read_bytes()
    root, unit, script = _write_installed(tmp_path, monkeypatch, script=shipped)
    dropin = unit.parent / (unit.name + ".d") / settings_mod._DROPIN_NAME
    dropin.parent.mkdir(parents=True, exist_ok=True)
    dropin.write_text("old\n")
    script.parent.chmod(0o555)
    dropin.parent.chmod(0o555)  # dir read-only, file writable

    calls = []
    async def _fake_systemctl(*args):
        calls.append(args)
        return 0, ""

    monkeypatch.setattr(settings_mod, "_systemctl", _fake_systemctl)
    notifications = []
    class DummyNotifications:
        async def add(self, **kw):
            notifications.append(kw)

    caplog.set_level(logging.INFO)
    try:
        from tinyagentos.startup_graceful_stop import refresh_installed_stop_files
        result = await refresh_installed_stop_files(PROJECT_DIR, notifications=DummyNotifications())
        from tinyagentos.routes.settings import _dropin_text
        assert dropin.read_text() == _dropin_text(unit.read_text())
        assert notifications == []
        assert result["problems"] == []
    finally:
        script.parent.chmod(0o755)
        dropin.parent.chmod(0o755)


class _Notes:
    def __init__(self):
        self.items = []

    async def add(self, **kw):
        self.items.append(kw)


async def _ok_systemctl(*args):
    return 0, ""


async def _refresh(project_dir, caplog):
    from tinyagentos.startup_graceful_stop import refresh_installed_stop_files

    notes = _Notes()
    caplog.set_level(logging.INFO)
    result = await refresh_installed_stop_files(project_dir, notifications=notes)
    return result, notes.items


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_file", ["unit", "dropin"])
async def test_undecodable_file_is_reported_and_does_not_raise(
    tmp_path, monkeypatch, caplog, bad_file,
):
    _root, unit, _script = _write_installed(tmp_path, monkeypatch, dropin_text="old\n")
    monkeypatch.setattr(settings_mod, "_systemctl", _ok_systemctl)
    dropin = unit.parent / (unit.name + ".d") / settings_mod._DROPIN_NAME
    target = unit if bad_file == "unit" else dropin
    target.write_bytes(target.read_bytes() + b"# caf\xe9\n")

    result, notes = await _refresh(PROJECT_DIR, caplog)

    assert "UnicodeDecodeError" in " ".join(result["problems"])
    assert len(notes) == 1


@pytest.mark.asyncio
async def test_blocked_script_does_not_stop_the_dropin_refresh(tmp_path, monkeypatch, caplog):
    _root, unit, script = _write_installed(tmp_path, monkeypatch, dropin_text="old\n")
    monkeypatch.setattr(settings_mod, "_systemctl", _ok_systemctl)
    dropin = unit.parent / (unit.name + ".d") / settings_mod._DROPIN_NAME
    script.chmod(0o444)
    try:
        result, notes = await _refresh(PROJECT_DIR, caplog)
    finally:
        script.chmod(0o644)

    assert dropin.read_text() == settings_mod._dropin_text(unit.read_text())
    assert result["changed"] == [str(dropin)]
    assert result["problems"] == []
    assert script.read_bytes() == OLD_SCRIPT
    assert not script.with_name(script.name + ".bak").exists()
    assert len(notes) == 1
    assert str(script) in notes[0]["message"]
    skips = [r for r in caplog.records if "refresh skipped" in r.getMessage()]
    assert len(skips) == 1


@pytest.mark.asyncio
async def test_unreadable_shipped_script_is_reported(tmp_path, monkeypatch, caplog):
    _root, unit, _script = _write_installed(tmp_path, monkeypatch)
    checkout = tmp_path / "checkout-without-scripts"
    checkout.mkdir()
    unit.write_text(f"[Service]\nWorkingDirectory={checkout}\n")
    monkeypatch.setattr(settings_mod, "_systemctl", _ok_systemctl)

    result, notes = await _refresh(checkout, caplog)

    assert "cannot read the shipped stop script" in " ".join(result["problems"])
    assert len(notes) == 1


@pytest.mark.asyncio
async def test_no_runner_says_so_and_keeps_the_install_server_advice(
    tmp_path, monkeypatch, caplog, runner_missing,
):
    """Point 5: "the next update refreshes the files" is only true when the
    root maintenance runner is there. With no runner the log line and the
    notification say plainly that the runner is missing and keep the old
    scripts/install-server.sh advice."""
    _root, unit, script = _write_installed(tmp_path, monkeypatch, script=OLD_SCRIPT)
    monkeypatch.setattr(settings_mod, "_systemctl", _ok_systemctl)
    script.parent.chmod(0o555)
    unit.parent.chmod(0o555)
    try:
        result, notes = await _refresh(PROJECT_DIR, caplog)
    finally:
        script.parent.chmod(0o755)
        unit.parent.chmod(0o755)

    skips = [r for r in caplog.records if "refresh skipped" in r.getMessage()]
    assert len(skips) == 1
    msg = skips[0].getMessage()
    assert "maintenance runner is missing" in msg
    assert "install-server.sh" in msg
    assert "next update refreshes" not in msg
    assert len(notes) == 1
    combined = (notes[0].get("title") or "") + " " + (notes[0].get("message") or "")
    assert "maintenance runner is missing" in combined.lower()
    assert "install-server.sh" in combined
    assert "next update refreshes" not in combined.lower()
    assert script.read_bytes() == OLD_SCRIPT
