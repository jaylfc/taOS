"""Shared helpers for the offline model route tests (tests/routes/test_offline_model*.py)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from httpx import ASGITransport, AsyncClient

import tinyagentos.routes.offline_model as om  # noqa: F401


def _fake_proc(returncode: int = 0, out: bytes = b"") -> MagicMock:
    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(return_value=(out, b""))
    return proc


def _helper_cmd(mock_exec) -> tuple[str, ...]:
    return tuple(str(arg) for arg in mock_exec.call_args.args)


async def _member_client(app) -> AsyncClient:
    auth_mgr = app.state.auth
    invite_code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite("member", invite_code, "Test Member", "", "memberpass123")
    member = auth_mgr.find_user("member")
    token = auth_mgr.create_session(user_id=member["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
    )


async def _make_available(app, tmp_path, monkeypatch) -> tuple[Path, Path]:
    """Point the route at a fake helper + metadata and init the settings store."""
    helper = tmp_path / "taos-llm"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    helper.chmod(0o755)
    metadata = tmp_path / "lfm3-1.7b.json"
    metadata.write_text(
        '{"name": "LFM3 1.7B", "licence": "Apache-2.0", '
        '"licence_note": "distributable", "performance_note": "runs on-device"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(om, "HELPER_PATH", helper)
    monkeypatch.setattr(om, "METADATA_PATH", metadata)
    # A start job left on app.state by an earlier test must not leak into this one.
    app.state.offline_start = None
    store = app.state.desktop_settings
    if store._db is None:
        await store.init()
    return helper, metadata


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------
