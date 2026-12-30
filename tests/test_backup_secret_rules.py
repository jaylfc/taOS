"""What leaves the box in the backup download and in the settings export.

Both files are built by the real routes from the same config, and neither may
hold a seeded secret, wherever a person or an agent framework put it.
"""
from __future__ import annotations

import io
import json
import tarfile
import time

import pytest
import yaml

from tinyagentos.secret_scrub import mask_address, mask_text

S = "Zq9secretZq9"  # in every seeded secret, in nothing else

ENTRIES = {
    "query": {"url": f"https://api.example.invalid/v1?api_key={S}"},
    "query, unknown name": {"url": f"https://api.example.invalid/v1?k={S}&api-version=2024-02-01"},
    "fragment": {"url": f"https://api.example.invalid/#access_token={S}"},
    "user without password": {"url": f"https://{S}@api.example.invalid/v1"},
    "password with a slash": {"url": f"postgres://app:12/{S}@db.invalid/x"},
    "password with an at sign": {"url": f"https://u:p@{S}@api.example.invalid/x"},
    "path": {"url": f"https://api.example.invalid/key/{S}/v1"},
    "no scheme": {"url": f"api.example.invalid/v1?api_key={S}"},
    "flag": {"command": f"serve --token {S} --port 1"},
    "flag with prefix": {"command": f"serve --hf-token={S}"},
    "quoted flag": {"command": f"serve --password 'a {S}'"},
    "docker -e": {"command": f"docker run -e API_KEY={S} img"},
    "docker -e, innocent name": {"command": f'docker run --env "FOO=a {S}" img'},
    "header flag": {"command": f"curl -H 'X-Custom: {S}' https://api.example.invalid"},
    "sign-in flag": {"command": f"curl -u me:{S} https://api.example.invalid"},
    "sh -c": {"command": f"sh -c \"serve --token {S}\""},
    "sshpass": {"command": f"sshpass -p {S} ssh box"},
    "argument list": {"args": ["--port", "1", "--token", S]},
    "argument list, -e": {"args": ["run", "-e", f"FOO={S}", "img"]},
    "api_keys": {"api_keys": [S, f"{S}2"]},
    "nested api_keys": {"api_keys": [{"label": "a", "v": S}]},
    "tokens by name": {"tokens": {"main": S}},
    "camel case": {"hfToken": S, "openaiApiKey": S},
    "joined": {"sshkey": S, "dbpassword": S},
    "env list": {"env": [f"FOO={S}"]},
    "env pairs": {"environment": [{"name": "FOO", "value": S}]},
    "pair": {"options": [{"name": "API_KEY", "value": S}]},
    "env text": {"env": f"A=1\nFOO={S}"},
    "headers": {"headers": {"X-Custom": S}},
    "webhook elsewhere": {"webhook_url": f"https://hooks.example.invalid/{S}"},
    "webhook endpoint": {"webhooks": [{"endpoint": f"https://hooks.example.invalid/{S}"}]},
    "webhook plain": {"webhooks": [f"https://hooks.example.invalid/{S}"]},
    "json in text": {"extra": json.dumps({"url": "https://x.invalid", "api_key": S})},
    "open key block": {"note": f"-----BEGIN PRIVATE KEY-----\n{S}"},
    "bearer": {"note": f"use Bearer {S}"},
}
HARMLESS = {
    "url": "https://api.example.invalid:8443/v1", "local": "http://127.0.0.1:7900",
    "command": "systemctl --user restart taosmd", "args": ["--port", "7900"],
    "model": "Qwen2.5-Coder-32B-Instruct-Q4_K_M.gguf", "image": "docker.io/library/debian:13",
    "max_tokens": 4096, "session_ttl": 3600, "keyboard_layout": "us", "enabled": True,
    "description": "Answers questions about key ideas", "headers": {"Accept": "text/plain"},
}


async def _files(client) -> dict:
    app = client._transport.app
    app.state.config_path.write_text(yaml.safe_dump({
        "agents": [{"name": label, **entry} for label, entry in ENTRIES.items()]
        + [{"name": "harmless", **HARMLESS}],
    }))
    app.state.config.agents = yaml.safe_load(app.state.config_path.read_text())["agents"]
    out = {}
    resp = await client.post("/api/backup")
    with tarfile.open(fileobj=io.BytesIO(resp.content), mode="r:gz") as tar:
        out["backup"] = yaml.safe_load(tar.extractfile("backup/config.yaml").read())["agents"]
    try:
        import tinyagentos.backup_export  # noqa: F401
    except ImportError:  # the release line has no settings export
        return out
    await app.state.agent_registry.init()
    await app.state.desktop_settings.init()
    resp = await client.get("/api/settings/export")
    assert resp.status_code == 200, resp.text
    assert S not in json.dumps(resp.json()["manifest"])
    out["export"] = resp.json()["agents"]["active"]
    return out


@pytest.mark.asyncio
async def test_no_file_holds_a_secret(client):
    leaks = [f"{kind}: {agent['name']}" for kind, agents in (await _files(client)).items()
             for agent in agents if S in json.dumps(agent)]
    assert leaks == []


@pytest.mark.asyncio
async def test_harmless_settings_stay_readable(client):
    for agents in (await _files(client)).values():
        assert agents[-1] == {"name": "harmless", **HARMLESS}


@pytest.mark.parametrize("unit", ["a", "-e ", '"', "x:", "://", "a@", "?", "\\", "key=", "a-", "redis-cli ", "http://a:"])
def test_long_text_does_not_stall_the_server(unit):
    start = time.monotonic()
    mask_text(unit * (60_000 // len(unit)))
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("address, shown", [
    ("https://alice:{S}@dav.example.invalid/alice@example.invalid", "@dav.example.invalid/alice@example.invalid"),
    ("https://alice:{S}@dav.example.invalid?to=bob@example.invalid", "@dav.example.invalid?to="),
    ("https://{S}@api.example.invalid/a@b", "@api.example.invalid/a@b"),
    ("https://u:p@{S}@api.example.invalid/a@b", "@api.example.invalid/a@b"),
    ("postgres://app:12/{S}@db.invalid/x", "@db.invalid/x"),
])
def test_the_sign_in_part_is_masked_when_a_later_part_holds_an_at_sign(address, shown):
    masked = mask_address(address.replace("{S}", S))
    assert S not in masked
    assert shown in masked, "the host must stay readable, a restore compares it"


@pytest.mark.parametrize("address", ["http://h.invalid:8080/a@b", "https://h.invalid/@scope/pkg@1"])
def test_an_address_without_a_sign_in_part_stays(address):
    assert mask_address(address) == address
