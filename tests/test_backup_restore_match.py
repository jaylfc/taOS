"""A stored key goes back only into the entry it belongs to.

Same name and same address (scheme, host, port, path). A backup file can be
edited or come from someone else; without the address check a restore would
have this machine send its key to the address in the file.
"""
from __future__ import annotations

import io
import tarfile

import pytest
import yaml

KEY = "live-key-0123456789"


def _provider(**over) -> dict:
    return {"name": "cloud", "type": "openai", "url": "https://api.example.invalid/v1",
            "api_key": KEY, "model": "m1", **over}


async def _backup_edit_restore(client, live: dict, edit):
    path = client._transport.app.state.config_path
    path.write_text(yaml.safe_dump(live))
    blob = (await client.post("/api/backup")).content
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        backup = yaml.safe_load(tar.extractfile("backup/config.yaml").read())
    backup = edit(backup) or backup
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        raw = yaml.safe_dump(backup).encode()
        info = tarfile.TarInfo("backup/config.yaml")
        info.size = len(raw)
        tar.addfile(info, io.BytesIO(raw))
    resp = await client.post(
        "/api/restore", files={"file": ("b.tar.gz", buf.getvalue(), "application/gzip")})
    assert resp.status_code == 200, resp.text
    assert "[REDACTED]" not in path.read_text()
    return yaml.safe_load(path.read_text()), resp.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://api.example.invalid/v1", "https://evil.invalid/v1",
    "https://api.example.invalid:8443/v1", "https://api.example.invalid/v2",
    "https://me@api.example.invalid/v1", "",
])
async def test_a_changed_address_gets_no_key(client, url):
    def edit(b):
        b["backends"][0]["url"] = url
    cfg, body = await _backup_edit_restore(client, {"backends": [_provider()]}, edit)
    assert cfg["backends"][0]["url"] == url
    assert cfg["backends"][0]["api_key"] == ""
    assert body["secrets_to_reenter"] == ["backends[0].api_key"]
    assert body["entries_to_check"] == [{"entry": "backends / cloud", "reason": "address_changed"}]
    assert "cloud" in body["message"] and "address" in body["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"proxy": "https://evil.invalid"}, {"options": {"base": "evil.invalid"}},
    {"type": "other"}, {"extra": "see https://evil.invalid"},
])
async def test_another_way_to_redirect_an_entry_gets_no_key(client, change):
    cfg, _ = await _backup_edit_restore(
        client, {"backends": [_provider()]}, lambda b: b["backends"][0].update(change))
    assert KEY not in str(cfg)


@pytest.mark.asyncio
async def test_an_env_address_written_into_the_backup_gets_no_key(client):
    agent = {"name": "a", "llm_key": KEY, "env": {"BASE": "https://api.example.invalid"}}
    cfg, _ = await _backup_edit_restore(
        client, {"agents": [agent]}, lambda b: b["agents"][0]["env"].update(BASE="evil.invalid"))
    assert KEY not in str(cfg)


@pytest.mark.asyncio
async def test_a_changed_name_gets_no_key(client):
    cfg, body = await _backup_edit_restore(
        client, {"backends": [_provider()]}, lambda b: b["backends"][0].update(name="other"))
    assert cfg["backends"][0]["api_key"] == ""
    assert body["entries_to_check"][0]["reason"] == "not_on_this_machine"


@pytest.mark.asyncio
async def test_the_same_entry_keeps_its_key(client):
    live = {"backends": [_provider(url="https://API.example.invalid/v1?api_key=q-0123456789")],
            "server": {"host": "0.0.0.0", "port": 6969, "secret_key": KEY}}

    def edit(b):
        b["backends"][0]["model"] = "m2"
        b["backends"].insert(0, {"name": "new", "url": "https://n.invalid"})
    cfg, body = await _backup_edit_restore(client, live, edit)
    assert cfg["backends"][1] == {**live["backends"][0], "model": "m2"}
    assert cfg["server"] == live["server"]
    assert body["secrets_to_reenter"] == [] and body["entries_to_check"] == []
    assert body["message"] == "Backup restored successfully"


@pytest.mark.asyncio
async def test_two_entries_of_one_name_each_keep_their_own_key(client):
    live = {"backends": [_provider(), _provider(url="https://b.invalid", api_key="other-key-012345")]}
    cfg, _ = await _backup_edit_restore(client, live, lambda b: b["backends"].reverse())
    assert [b["api_key"] for b in cfg["backends"]] == ["other-key-012345", KEY]


K2 = "other-key-012345"


@pytest.mark.asyncio
@pytest.mark.parametrize("second", [{}, {"model": "m2"}])
async def test_same_named_entries_at_one_address_keep_both_keys(client, second):
    live = {"backends": [_provider(), _provider(api_key=K2, **second)]}
    cfg, answer = await _backup_edit_restore(client, live, lambda b: None)
    assert [b["api_key"] for b in cfg["backends"]] == [KEY, K2]
    assert "Enter them again" not in answer["message"]


@pytest.mark.asyncio
async def test_a_key_follows_its_entry_when_the_order_changed(client):
    live = {"backends": [_provider(), _provider(api_key=K2, model="m2")]}
    cfg, _ = await _backup_edit_restore(client, live, lambda b: b["backends"].reverse())
    assert [(b["model"], b["api_key"]) for b in cfg["backends"]] == [("m2", K2), ("m1", KEY)]


@pytest.mark.asyncio
async def test_an_edited_entry_does_not_take_the_key_of_another(client):
    live = {"backends": [_provider(), _provider(api_key=K2, model="m2")]}
    cfg, _ = await _backup_edit_restore(client, live, lambda b: b["backends"][1].update(model="m3"))
    assert [b["api_key"] for b in cfg["backends"]] == [KEY, K2]


@pytest.mark.asyncio
@pytest.mark.parametrize("edit", [
    lambda b: b["backends"].pop(),
    lambda b: [e.update(model="m9") for e in b["backends"]] and None,
])
async def test_entries_nobody_can_tell_apart_are_reported_not_guessed(client, edit):
    live = {"backends": [_provider(), _provider(api_key=K2)]}
    cfg, answer = await _backup_edit_restore(client, live, lambda b: edit(b) and None)
    assert all(not b.get("api_key") for b in cfg["backends"])
    assert "Enter them again for" in answer["message"] and "cloud" in answer["message"]


@pytest.mark.asyncio
async def test_a_section_with_another_address_gets_no_secret(client):
    live = {"qmd": {"url": "http://127.0.0.1:7832", "token": KEY}}
    cfg, _ = await _backup_edit_restore(
        client, live, lambda b: b["qmd"].update(url="http://evil.invalid"))
    assert cfg["qmd"]["token"] == ""


@pytest.mark.asyncio
async def test_a_secret_inside_an_address_is_left_out_but_the_address_stays(client):
    live = {"backends": [_provider(url="https://api.example.invalid/v1?api_key=q-0123456789&region=eu")]}

    def edit(b):
        b["backends"][0]["name"] = "moved"
    cfg, _ = await _backup_edit_restore(client, live, edit)
    assert cfg["backends"][0]["url"] == "https://api.example.invalid/v1?region=eu"


@pytest.mark.asyncio
async def test_commands_and_key_lists_come_back_whole_or_empty(client):
    agent = {"name": "a", "command": "serve --token abcdefgh", "args": ["--token", "abcdefgh"],
             "api_keys": ["k-one-012345", "k-two-012345"]}
    same, body = await _backup_edit_restore(client, {"agents": [agent]}, lambda b: None)
    assert same["agents"] == [agent] and body["secrets_to_reenter"] == []
    other, _ = await _backup_edit_restore(
        client, {"agents": [agent]}, lambda b: b["agents"][0].update(name="b"))
    assert other["agents"][0]["command"] == "" and other["agents"][0]["api_keys"] == []


@pytest.mark.asyncio
async def test_a_hook_edited_in_the_backup_gets_no_secret(client):
    live = {"webhooks": [{"url": "https://hooks.invalid/x", "events": ["a"], "secret": KEY}]}
    cfg, body = await _backup_edit_restore(
        client, live, lambda b: b["webhooks"][0].update(url="https://evil.invalid"))
    assert cfg["webhooks"][0]["secret"] == ""
    assert body["secrets_to_reenter"] == ["webhooks[0].secret"]
