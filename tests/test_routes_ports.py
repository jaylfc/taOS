"""Tests for ports audit route."""
from __future__ import annotations

import pytest


@pytest.mark.asyncio
class TestPortsAuditRoute:
    async def test_audit_returns_findings(self, client, monkeypatch):
        import tinyagentos.routes.ports as ports_route

        class _R:
            stdout = ""
            returncode = 0

        monkeypatch.setattr(ports_route.subprocess, "run", lambda *a, **k: _R())
        resp = await client.get("/api/ports/audit")
        assert resp.status_code == 200
        data = resp.json()
        assert "findings" in data
        assert isinstance(data["findings"], list)
