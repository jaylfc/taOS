"""Tests for taosctl ports command group."""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from tinyagentos.cli.taosctl.commands import ports
from tinyagentos.db_migrations import PORT_REGISTRY_SCHEMA


class _FakeClient:
    def __init__(self, data_dir):
        self._data_dir = data_dir


def _make_db(data_dir: Path, ports_list):
    db_path = data_dir / "port_registry.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(PORT_REGISTRY_SCHEMA)
    for svc, port in ports_list:
        conn.execute(
            "INSERT INTO port_registry (id, app_service_id, port, owner, purpose, created) "
            "VALUES (?, ?, ?, ?, ?, 1.0)",
            (svc, svc, port, "owner", "purpose"),
        )
    conn.commit()
    conn.close()


def test_ports_list_returns_registered_rows(tmp_path):
    _make_db(tmp_path, [("svc-high", 32768)])
    client = _FakeClient(tmp_path)
    args = argparse.Namespace(client=client)
    result = ports._list(args, client)
    # _list is async
    import asyncio
    if asyncio.iscoroutine(result):
        result = asyncio.run(result)
    assert any(r["port"] == 32768 for r in result)


def test_ports_audit_lists_outside_pool_as_move_later(tmp_path, monkeypatch):
    _make_db(tmp_path, [("svc-high", 32768)])
    client = _FakeClient(tmp_path)
    args = argparse.Namespace(client=client)

    class _R:
        stdout = ""
        returncode = 0

    monkeypatch.setattr(ports.subprocess, "run", lambda *a, **k: _R())
    findings = ports._audit(args, client)
    match = [f for f in findings if f.get("port") == 32768]
    assert match, findings
    assert match[0].get("status") == "outside pool, move later"


def test_high_port_kept_working_not_moved(tmp_path):
    _make_db(tmp_path, [("svc-high", 32768)])
    client = _FakeClient(tmp_path)
    args = argparse.Namespace(client=client)
    result = ports._list(args, client)
    import asyncio
    if asyncio.iscoroutine(result):
        result = asyncio.run(result)
    assert result[0]["port"] == 32768
