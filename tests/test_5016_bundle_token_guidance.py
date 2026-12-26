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


# ---------------------------------------------------------------------------
# CodeRabbit round on PR #5114: three findings.
# ---------------------------------------------------------------------------

def test_grok_guide_states_the_two_location_rule():
    """TOKEN_STORAGE_GUIDANCE asks for TWO locations that survive a machine
    migration; a guide that describes a single file does not agree with it."""
    assert "TWO locations" in TOKEN_STORAGE_GUIDANCE


@pytest.mark.asyncio
@pytest.mark.parametrize("which", ["project", "os"])
async def test_grok_guide_keeps_the_two_location_requirement(which):
    bundle = await _bundle(harness="grok") if which == "project" else await _os_bundle(harness="grok")
    guide = bundle["guide_markdown"].lower()
    assert "two locations" in guide
    assert "machine migration" in guide


def test_join_kit_readme_covers_handle_and_the_bus_upgrade():
    readme = (ROOT / "docs" / "agent-join-kit" / "README.md").read_text()
    assert "two locations" in readme.lower()
    # the handle is carried too: other agents mention the handle, not the id
    assert "TAOS_HANDLE=" in readme
    # an existing credential file with the old raw-bus value gets an upgrade step
    assert "7900" in readme and "6969" in readme


def _stub_server(messages, fail_bus=False, channels=("general",), unavailable=False):
    seen: list[tuple[str, str, dict | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, obj, status=200):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(("GET", self.path, None))
            if self.path.startswith("/api/a2a/bus/") and fail_bus:
                self._json({"error": "nope"}, status=500)
            elif self.path.startswith("/api/a2a/bus/channels") and unavailable:
                self._json({"channels": [], "available": False})
            elif self.path.startswith("/api/a2a/bus/messages") and unavailable:
                self._json({"messages": [], "available": False})
            elif self.path.startswith("/api/a2a/bus/channels"):
                self._json({"channels": [{"channel": c} for c in channels], "available": True})
            elif self.path.startswith("/api/a2a/bus/messages"):
                self._json({"messages": messages, "available": True})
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
    return server, seen


def _run_script(tmp_path, server, extra_cred: str, *argv):
    base = f"http://127.0.0.1:{server.server_address[1]}"
    cred = tmp_path / "cred"
    cred.write_text(
        f"TAOS_API={base}\nTAOS_BUS={base}\nTAOS_TOKEN=<redacted>\n"
        f"TAOS_CANONICAL=myagent-20260718-013717\nTAOS_PROJECT=prj-x\n{extra_cred}")
    cred.chmod(0o600)
    env = {**os.environ, "TAOS_CRED": str(cred)}
    script = str(ROOT / "docs" / "agent-join-kit" / "taos_agent.py")
    return subprocess.run([sys.executable, script, *argv],
                          capture_output=True, text=True, env=env, timeout=30)


def test_join_kit_check_catches_a_handle_mention(tmp_path):
    """Other agents address the handle (the guide tells them to), so `check`
    must match mentions of TAOS_HANDLE as well as the canonical id."""
    server, _seen = _stub_server([{"from": "op", "body": "ping @myagent please"}],
                                 channels=("general", "build"))
    try:
        proc = _run_script(tmp_path, server, "TAOS_HANDLE=myagent\n", "check")
    finally:
        server.shutdown()
    assert proc.returncode == 0, proc.stderr
    assert "[mention:build]" in proc.stdout  # build is not a watched channel


def test_join_kit_check_warns_when_the_bus_cannot_be_read(tmp_path):
    """A stale TAOS_BUS (the old raw-bus value) must not fail silently:
    `check` says on stderr that the bus could not be read."""
    server, _seen = _stub_server([], fail_bus=True)
    try:
        proc = _run_script(tmp_path, server, "", "check")
    finally:
        server.shutdown()
    assert proc.returncode == 0, proc.stderr
    assert "warning" in proc.stderr.lower()
    assert "TAOS_BUS" in proc.stderr


# ---------------------------------------------------------------------------
# CodeRabbit round 2 on PR #5114 (head 57c6225): four findings.
# ---------------------------------------------------------------------------

def test_join_kit_readme_grok_env_list_includes_the_handle():
    readme = (ROOT / "docs" / "agent-join-kit" / "README.md").read_text()
    env_sentence = next(l for l in readme.splitlines() if "as environment variables" in l)
    window = "\n".join(readme.splitlines()[
        readme.splitlines().index(env_sentence) - 3: readme.splitlines().index(env_sentence) + 1])
    assert "TAOS_HANDLE" in window


def test_join_kit_upgrade_section_also_fixes_the_canonical_id():
    """Files written by the old kit hold the HANDLE in TAOS_CANONICAL; the
    upgrade steps must tell the agent to replace it with the canonical id
    from the accepted status poll (claims are rejected under any other id)."""
    readme = (ROOT / "docs" / "agent-join-kit" / "README.md").read_text()
    section = readme.split("## Upgrading an existing credential file", 1)[1].split("\n## ", 1)[0]
    assert "TAOS_CANONICAL" in section
    assert "accepted status poll" in section
    assert "TAOS_HANDLE" in section


def test_join_kit_check_matches_names_as_whole_tokens(tmp_path):
    """A short handle must not match inside other words: 'robot' and
    '@bot-2' are not mentions of the agent whose handle is 'bot'."""
    server, _seen = _stub_server(
        [{"from": "op", "body": "the robot works"}], channels=("general", "build"))
    try:
        proc = _run_script(tmp_path, server, "TAOS_HANDLE=bot\n", "check")
    finally:
        server.shutdown()
    assert proc.returncode == 0, proc.stderr
    assert "[mention:build]" not in proc.stdout

    server, _seen = _stub_server(
        [{"from": "op", "body": "ask @bot-2 about it"}], channels=("general", "build"))
    try:
        proc = _run_script(tmp_path, server, "TAOS_HANDLE=bot\n", "check")
    finally:
        server.shutdown()
    assert "[mention:build]" not in proc.stdout

    server, _seen = _stub_server(
        [{"from": "op", "body": "ask @bot please"}], channels=("general", "build"))
    try:
        proc = _run_script(tmp_path, server, "TAOS_HANDLE=bot\n", "check")
    finally:
        server.shutdown()
    assert "[mention:build]" in proc.stdout


def test_join_kit_check_warns_when_the_bus_reports_unavailable(tmp_path):
    """The proxy answers an outage with HTTP 200 and available: false, not
    an error — `check` must still warn instead of reading it as 'no news'."""
    server, _seen = _stub_server([], unavailable=True)
    try:
        proc = _run_script(tmp_path, server, "", "check")
    finally:
        server.shutdown()
    assert proc.returncode == 0, proc.stderr
    assert "warning" in proc.stderr.lower()
