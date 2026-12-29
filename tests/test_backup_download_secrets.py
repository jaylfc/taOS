"""The downloadable backup (POST /api/backup) never carries secret values.

config.yaml holds provider keys, agent keys, webhook URLs and env values.
The download leaves the box (Downloads folder, cloud drives, chat), so the
copy of config.yaml inside it has every secret value replaced by the
redaction marker. Restore keeps the live value wherever the marker is, so
restoring a backup onto the same install never wipes a working secret.
"""
from __future__ import annotations

import io
import tarfile

import pytest
import yaml

SECRETS = {
    "backend_key": "sk-live-backendkey-0123456789abcdef",
    "agent_key": "agentllmkey-0123456789abcdef",
    "webhook": "https://discord.com/api/webhooks/123456/hooktoken-abcdef0123456789",
    "env_val": "envsecretvalue-0123456789",
    "server_secret": "serversecretvalue-0123456789",
    "conn_pw": "dbpassword-0123456789",
}


def _seed_config(path) -> None:
    data = yaml.safe_load(path.read_text()) or {}
    data.setdefault("server", {})["secret_key"] = SECRETS["server_secret"]
    data["backends"] = [{
        "name": "cloud", "type": "openai", "url": "https://api.example.invalid/v1",
        "api_key": SECRETS["backend_key"], "priority": 1, "enabled": True,
    }]
    data["agents"] = [{
        "name": "helper", "host": "127.0.0.1", "qmd_index": "helper",
        "llm_key": SECRETS["agent_key"],
        "env": {"TZ": "Europe/London", "SOME_SETTING": SECRETS["env_val"]},
        "memory_url": f"postgres://app:{SECRETS['conn_pw']}@db.invalid/x",
    }]
    data["webhooks"] = [{"url": SECRETS["webhook"], "events": ["agent.error"]}]
    path.write_text(yaml.safe_dump(data))


async def _download(client) -> bytes:
    resp = await client.post("/api/backup")
    assert resp.status_code == 200, resp.text
    return resp.content


@pytest.mark.asyncio
async def test_backup_download_contains_no_secret_values(client):
    config_path = client._transport.app.state.config_path
    _seed_config(config_path)

    blob = await _download(client)
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        members = [m for m in tar.getmembers() if m.isfile()]
        assert any(m.name == "backup/config.yaml" for m in members)
        for m in members:
            content = tar.extractfile(m).read()
            for label, value in SECRETS.items():
                assert value.encode() not in content, (
                    f"{label} secret found verbatim in backup member {m.name}"
                )
        cfg = yaml.safe_load(tar.extractfile("backup/config.yaml").read())
    # Non-secret settings survive so the backup is still useful.
    assert cfg["backends"][0]["url"] == "https://api.example.invalid/v1"
    assert cfg["agents"][0]["env"]["TZ"] == "Europe/London"
    assert cfg["agents"][0]["name"] == "helper"


@pytest.mark.asyncio
async def test_restoring_a_redacted_backup_keeps_live_secrets(client):
    config_path = client._transport.app.state.config_path
    _seed_config(config_path)
    blob = await _download(client)

    # Change a non-secret setting after the backup, then restore it.
    live = yaml.safe_load(config_path.read_text())
    live["backends"][0]["priority"] = 7
    config_path.write_text(yaml.safe_dump(live))

    resp = await client.post(
        "/api/restore",
        files={"file": ("b.tar.gz", blob, "application/gzip")},
    )
    assert resp.status_code == 200, resp.text

    restored = yaml.safe_load(config_path.read_text())
    assert restored["backends"][0]["priority"] == 1  # the backup's value
    assert restored["backends"][0]["api_key"] == SECRETS["backend_key"]
    assert restored["agents"][0]["llm_key"] == SECRETS["agent_key"]
    assert restored["agents"][0]["env"]["SOME_SETTING"] == SECRETS["env_val"]
    assert restored["webhooks"][0]["url"] == SECRETS["webhook"]
    assert restored["server"]["secret_key"] == SECRETS["server_secret"]
    assert SECRETS["conn_pw"] in restored["agents"][0]["memory_url"]
    assert "[REDACTED]" not in config_path.read_text()


@pytest.mark.asyncio
async def test_restoring_a_redacted_backup_on_a_box_without_the_secret(client):
    """A secret the restoring install does not have is left empty and named
    in the response, never written as the literal marker."""
    config_path = client._transport.app.state.config_path
    _seed_config(config_path)
    blob = await _download(client)

    live = yaml.safe_load(config_path.read_text())
    live["backends"] = []
    config_path.write_text(yaml.safe_dump(live))

    resp = await client.post(
        "/api/restore",
        files={"file": ("b.tar.gz", blob, "application/gzip")},
    )
    assert resp.status_code == 200, resp.text
    restored = yaml.safe_load(config_path.read_text())
    assert restored["backends"][0]["name"] == "cloud"
    assert restored["backends"][0]["api_key"] == ""
    assert "[REDACTED]" not in config_path.read_text()
    assert any("api_key" in p for p in resp.json().get("secrets_to_reenter", []))


@pytest.mark.asyncio
async def test_old_format_backup_with_real_values_still_restores(client):
    config_path = client._transport.app.state.config_path
    _seed_config(config_path)
    old = yaml.safe_load(config_path.read_text())
    old["backends"][0]["api_key"] = "sk-from-old-backup-0123456789"

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        raw = yaml.safe_dump(old).encode()
        info = tarfile.TarInfo("backup/config.yaml")
        info.size = len(raw)
        tar.addfile(info, io.BytesIO(raw))
    resp = await client.post(
        "/api/restore",
        files={"file": ("old.tar.gz", buf.getvalue(), "application/gzip")},
    )
    assert resp.status_code == 200, resp.text
    restored = yaml.safe_load(config_path.read_text())
    assert restored["backends"][0]["api_key"] == "sk-from-old-backup-0123456789"


@pytest.mark.asyncio
async def test_reordered_webhooks_never_swap_secrets(client):
    """Webhooks have no name or id. If the live list changed after the
    backup, a hook's URL must not be copied onto a different hook."""
    config_path = client._transport.app.state.config_path
    data = yaml.safe_load(config_path.read_text()) or {}
    hook_a = "https://discord.com/api/webhooks/1/aaaaaaaaaaaaaaaaaaaa"
    hook_b = "https://discord.com/api/webhooks/2/bbbbbbbbbbbbbbbbbbbb"
    data["webhooks"] = [
        {"url": hook_a, "events": ["agent.error"]},
        {"url": hook_b, "events": ["task.done"]},
    ]
    config_path.write_text(yaml.safe_dump(data))
    blob = await _download(client)

    live = yaml.safe_load(config_path.read_text())
    live["webhooks"] = list(reversed(live["webhooks"]))
    config_path.write_text(yaml.safe_dump(live))

    resp = await client.post(
        "/api/restore", files={"file": ("b.tar.gz", blob, "application/gzip")},
    )
    assert resp.status_code == 200, resp.text
    hooks = yaml.safe_load(config_path.read_text())["webhooks"]
    assert hooks[0]["events"] == ["agent.error"]
    assert hooks[0]["url"] in ("", hook_a)
    assert hooks[1]["url"] in ("", hook_b)
    assert len(resp.json()["secrets_to_reenter"]) == 2


@pytest.mark.asyncio
async def test_numeric_secret_values_are_redacted(client):
    config_path = client._transport.app.state.config_path
    data = yaml.safe_load(config_path.read_text()) or {}
    data.setdefault("server", {})["unlock_pin"] = 482913
    config_path.write_text(yaml.safe_dump(data))
    blob = await _download(client)
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        cfg = yaml.safe_load(tar.extractfile("backup/config.yaml").read())
    assert cfg["server"]["unlock_pin"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_numeric_secret_survives_a_same_install_restore(client):
    config_path = client._transport.app.state.config_path
    data = yaml.safe_load(config_path.read_text()) or {}
    data.setdefault("server", {})["unlock_pin"] = 482913
    config_path.write_text(yaml.safe_dump(data))
    blob = await _download(client)
    resp = await client.post(
        "/api/restore", files={"file": ("b.tar.gz", blob, "application/gzip")},
    )
    assert resp.status_code == 200, resp.text
    assert yaml.safe_load(config_path.read_text())["server"]["unlock_pin"] == 482913
    assert resp.json()["secrets_to_reenter"] == []
