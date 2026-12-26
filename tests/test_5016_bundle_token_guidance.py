"""#5016: the connection bundle must teach an invited agent how to keep its
token working — refresh and rotation in `apis` and in the guide — and the
storage rule it states must be the one the token itself arrives with.
The join kit's example credential file must point at the controller's bus
proxy, and its script must work with that file.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tinyagentos.agent_registry_store import (
    AGENT_TOKEN_REFRESH_GRACE_SECONDS,
    AGENT_TOKEN_TTL_SECONDS,
    TOKEN_STORAGE_GUIDANCE,
)
from tinyagentos.routes.project_invites import (
    build_connection_bundle,
    build_os_connection_bundle,
)

ROOT = Path(__file__).resolve().parent.parent
TTL_DAYS = AGENT_TOKEN_TTL_SECONDS // 86400
GRACE_DAYS = AGENT_TOKEN_REFRESH_GRACE_SECONDS // 86400


def _patches():
    return (
        patch("tinyagentos.routes.project_invites._enumerate_lan_ips", return_value=["192.168.1.1"]),
        patch("tinyagentos.taosnet.mesh.mesh_status", return_value={"joined": True, "node_ip": "100.64.0.7"}),
        patch("tinyagentos.routes.agent_deploy.controller_callback_host", return_value=None),
    )


async def _bundle(kind: str = "agent", harness: str = "claude"):
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    invite_record = {"invite_id": "123456", "kind": kind, "check_interval_secs": 1800}
    project = {"id": "prj_test", "name": "Test", "slug": "test"}
    p1, p2, p3 = _patches()
    with p1, p2, p3:
        return await build_connection_bundle(
            req, invite_record=invite_record, project=project,
            agent_handle="test-claude", granted_scopes=["project_tasks", "a2a_send", "a2a_receive"],
            check_interval_secs=1800, harness=harness)


async def _os_bundle(harness: str = "claude"):
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    invite_record = {"invite_id": "123456", "check_interval_secs": 1800}
    p1, p2, p3 = _patches()
    with p1, p2, p3:
        return await build_os_connection_bundle(
            req, invite_record=invite_record, agent_handle="test-claude",
            granted_scopes=["a2a_send", "a2a_receive"], check_interval_secs=1800, harness=harness)


# --------------------------------------------------------------------- apis

@pytest.mark.asyncio
async def test_normal_invite_bundle_lists_refresh_and_rotate():
    bundle = await _bundle()
    assert bundle["apis"]["token_refresh"] == "/api/agents/registry/refresh-token"
    assert bundle["apis"]["token_rotate"] == "/api/agents/registry/{canonical_id}/rotate-tokens"
    assert "token" not in bundle and "token" not in bundle["auth"]


@pytest.mark.asyncio
async def test_cloud_agent_bundle_lists_refresh_and_rotate():
    bundle = await _bundle(kind="cloud_agent")
    assert bundle["apis"]["token_refresh"] == "/api/agents/registry/refresh-token"
    assert bundle["apis"]["token_rotate"] == "/api/agents/registry/{canonical_id}/rotate-tokens"
    assert "token" not in bundle and "token" not in bundle["auth"]


@pytest.mark.asyncio
async def test_os_bundle_lists_refresh_and_rotate():
    bundle = await _os_bundle()
    assert bundle["apis"]["token_refresh"] == "/api/agents/registry/refresh-token"
    assert bundle["apis"]["token_rotate"] == "/api/agents/registry/{canonical_id}/rotate-tokens"


# -------------------------------------------------------------------- guide

@pytest.mark.asyncio
@pytest.mark.parametrize("which", ["project", "os"])
async def test_guide_says_when_to_refresh_and_when_to_rotate(which):
    bundle = await _bundle() if which == "project" else await _os_bundle()
    guide = bundle["guide_markdown"]
    assert "/api/agents/registry/refresh-token" in guide
    assert "/api/agents/registry/{canonical_id}/rotate-tokens" in guide
    # the real values, read from the store's constants — not typed numbers
    assert f"{TTL_DAYS} days" in guide
    assert f"{GRACE_DAYS} days" in guide


@pytest.mark.asyncio
@pytest.mark.parametrize("which", ["project", "os"])
async def test_grok_guide_names_no_rule_the_token_itself_forbids(which):
    """TOKEN_STORAGE_GUIDANCE tells the agent to keep the token in 0600 files
    outside any git tree. A guide that says 'never write the token to a file'
    contradicts the credential it arrives with, so that rule must be gone —
    and the agreed rule (secret store if there is one, else the 0600 file in
    a 0700 folder) must be what the Grok section says."""
    assert "0600" in TOKEN_STORAGE_GUIDANCE  # the rule the guide must agree with
    bundle = await _bundle(harness="grok") if which == "project" else await _os_bundle(harness="grok")
    guide = bundle["guide_markdown"]
    assert "Never write the token to a file" not in guide
    assert "ONLY via the Grok secure form" not in guide
    assert "0600" in guide and "0700" in guide
    assert "outside any git" in guide
    assert "chat message" in guide  # the never-in-chat rule stays
    assert "every bot on this Grok account" in guide  # the shared warning stays


# ----------------------------------------------------------------- join kit

def test_join_kit_readme_points_the_bus_at_the_controller():
    readme = (ROOT / "docs" / "agent-join-kit" / "README.md").read_text()
    assert "TAOS_BUS=http://<host>:7900" not in readme
    assert "TAOS_BUS=http://<host>:6969" in readme
    # the canonical id is not the handle, and it does not come from redeem
    assert "<agent_handle from redeem" not in readme
    canonical_line = next(l.strip() for l in readme.splitlines()
                          if l.strip().startswith("TAOS_CANONICAL="))
    assert "canonical id" in canonical_line and "status poll" in canonical_line
    # the README's own Grok storage wording agrees with the guidance too
    assert "Never\n  write the token to a file" not in readme
    assert "must be stored **only** via the Grok secure form" not in readme


def test_join_kit_script_uses_the_controller_proxy_paths():
    src = (ROOT / "docs" / "agent-join-kit" / "taos_agent.py").read_text()
    assert "/api/a2a/bus/messages" in src
    assert "/api/a2a/bus/channels" in src
    assert "/api/a2a/bus/send" in src
    assert "TAOS_BUS=http://<host>:7900" not in src


def test_join_kit_script_works_with_the_corrected_file(tmp_path):
    """Run the kit's script against a stub controller: with TAOS_BUS pointing
    at the controller (as the corrected README says), `check` reads mentions
    through the proxy paths and `say` posts through the proxy send path."""
    seen: list[tuple[str, str, dict | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, obj):
            body = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(("GET", self.path, None))
            if self.path.startswith("/api/a2a/bus/channels"):
                self._json({"channels": [{"channel": "general"}], "available": True})
            elif self.path.startswith("/api/a2a/bus/messages"):
                self._json({"messages": [{"from": "op", "body": "ping myagent-20260718-013717"}],
                            "available": True})
            elif self.path.startswith("/api/projects/"):
                self._json({"items": []})
            else:
                self._json({})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            seen.append(("POST", self.path, payload))
            self._json({"ok": True})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    cred = tmp_path / "cred"
    cred.write_text(
        f"TAOS_API={base}\nTAOS_BUS={base}\nTAOS_TOKEN=<redacted>\n"
        "TAOS_CANONICAL=myagent-20260718-013717\nTAOS_PROJECT=prj-x\n")
    cred.chmod(0o600)
    env = {**os.environ, "TAOS_CRED": str(cred)}
    script = str(ROOT / "docs" / "agent-join-kit" / "taos_agent.py")
    try:
        check = subprocess.run([sys.executable, script, "check"],
                               capture_output=True, text=True, env=env, timeout=30)
        assert check.returncode == 0, check.stderr
        assert "[mention:general]" in check.stdout
        say = subprocess.run([sys.executable, script, "say", "general", "hello"],
                             capture_output=True, text=True, env=env, timeout=30)
        assert say.returncode == 0, say.stderr
    finally:
        server.shutdown()
    posts = [p for p in seen if p[0] == "POST"]
    assert posts and posts[0][1] == "/api/a2a/bus/send"
    assert posts[0][2]["thread"] == "general" and posts[0][2]["body"] == "hello"
    assert all(not p[1].startswith("/a2a/") for p in seen)
