"""Startup must not try to rewrite system stop files it cannot write.

The service user cannot write /usr/local/bin or /etc. The refresh belongs to
the privileged install (scripts/install-server.sh) and the update route
(/api/settings/update). This drives the real app lifespan.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
import yaml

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


@pytest.mark.asyncio
async def test_unwritable_stop_refresh_logs_once_and_does_not_raise(
    tmp_path, monkeypatch, caplog,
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
            assert "install-server.sh" in text
            assert "/api/settings/update" in text
            assert "Permission denied" not in text
            assert records[0].exc_info is None
            assert records[0].levelno < logging.ERROR
            assert app.state.graceful_stop_refresh["problems"] == []
            assert script.read_bytes() == OLD_SCRIPT
    finally:
        script.parent.chmod(0o755)
        unit.parent.chmod(0o755)
