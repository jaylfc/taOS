"""RED tests for PR #4828 review round (tsk-yfoaf3): the record is what the
OWNER grants, not what an agent declares.

1. An agent's own credential must NOT be able to rewrite its own permissions
   record (the lead reproduced: network deny became allow, 200). The route
   must refuse agent credentials exactly as `_memory_read_target` in
   routes/agents.py does, and the refusal must be a test like
   tests/test_memory_read_refuses_agent_tokens.py.
2. Undeclared fields must stay undeclared: every AgentPermissions field is
   None by default and only sent fields are stored (exclude_unset), so
   {"filesystem": "read"} is NOT saved with network allow / clipboard yes.
   Same in scripts/manifest.schema.json (no defaults that invent grants).

Command: nice -n 19 python3 -m pytest -q tests/test_agent_permissions_review.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_permissions import validate_permissions

_REPO = Path(__file__).resolve().parent.parent


# --- defect 1: an agent token must not rewrite its own record ---------------

@pytest.mark.asyncio
async def test_agent_token_cannot_rewrite_own_permissions(app):
    """The record is what the OWNER grants. An agent presenting its own bound
    local token must get 403, and its record must be untouched."""
    from tinyagentos.config import load_config, save_config_locked

    config = app.state.config
    agent = next(a for a in config.agents if a["name"] == "test-agent")
    # Seed a deny on the PERSISTED record so a successful rewrite is observable.
    agent["permissions"] = {"filesystem": "read", "network": "deny",
                            "clipboard": "no", "camera": "no", "audio": "no"}
    await save_config_locked(config, config.config_path)
    token = app.state.auth.mint_agent_local_token("test-agent")
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as bare:
        r = await bare.put(
            "/api/agents/test-agent/declared-permissions",
            json={"filesystem": "read", "network": "allow", "clipboard": "yes"},
        )
    assert r.status_code == 403, (
        f"an agent's own token must not rewrite its permissions record; "
        f"got {r.status_code} {r.text!r}"
    )
    # The persisted record is unchanged: still deny, not the allow the agent asked for.
    fresh = load_config(config.config_path)
    rec = next(a for a in fresh.agents if a["name"] == "test-agent")
    assert rec.get("permissions", {}).get("network") == "deny", (
        "the agent rewrote its own record despite the refusal"
    )


# --- defect 2: undeclared fields stay undeclared ----------------------------

def test_partial_declaration_stores_only_sent_fields():
    """{"filesystem": "read"} must NOT be saved with network allow and
    clipboard yes: undeclared fields are None and only sent fields persist."""
    perms = validate_permissions({"filesystem": "read"})
    assert perms.filesystem == "read"
    assert perms.network is None, "an undeclared network must not default to allow"
    assert perms.clipboard is None, "an undeclared clipboard must not default to yes"
    assert perms.camera is None
    assert perms.audio is None
    stored = perms.to_dict()
    assert stored == {"filesystem": "read"}, (
        f"only the sent field may be stored, got {stored!r}"
    )


def test_full_declaration_stores_every_sent_field():
    perms = validate_permissions({
        "filesystem": "read", "network": "deny", "clipboard": "no",
        "camera": "no", "audio": "no",
    })
    stored = perms.to_dict()
    assert stored["filesystem"] == "read"
    assert stored["network"] == "deny"
    assert stored["clipboard"] == "no"
    assert "filesystem" in stored and "network" in stored


def test_invalid_value_still_rejected():
    with pytest.raises(ValidationError):
        validate_permissions({"filesystem": "yeet"})


def test_unknown_key_still_rejected():
    with pytest.raises(ValidationError):
        validate_permissions({"superuser": "yes"})


# --- defect 2b: the JSON schema must not invent grants either ---------------

def test_manifest_schema_has_no_grant_defaults():
    schema = json.loads((_REPO / "scripts/manifest.schema.json").read_text())
    agent_perms = schema["$defs"]["AgentPermissions"]
    for field, spec in agent_perms["properties"].items():
        assert "default" not in spec, (
            f"manifest.schema.json AgentPermissions.{field} carries a default; "
            "an undeclared field must not become a grant"
        )
    assert agent_perms.get("additionalProperties") is False, (
        "the schema must keep rejecting unknown keys"
    )