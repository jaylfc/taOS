"""The signed list of agent names the controller sends to taOSmd (tsk-rgrmbh).

RED-FIRST: these tests fail on origin/dev (tinyagentos/a2a_names.py did not
exist, the registry had no revision storage). They check the wire form against
the public key the same way taOSmd does, the revision rules from the binding
answers (bus 15389), and that no key, token or full list ever reaches a log
line. Every send goes to a stand-in; nothing touches the live bus.
"""

from __future__ import annotations

import base64
import json
import logging

import pytest
import pytest_asyncio

from tinyagentos import a2a_names
from tinyagentos.agent_registry_store import (
    AgentRegistryStore,
    load_or_create_signing_keypair,
    mint_registry_token,
    verify_registry_token,
)

BUS = "bus-1"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentRegistryStore(tmp_path / "agent_registry.db")
    await s.init()
    yield s
    await s.close()


@pytest.fixture
def keypair(tmp_path):
    return load_or_create_signing_keypair(tmp_path / "keys")


async def _register(store, handle, *, status="active", display_name="", **kw):
    rec = await store.register(framework="test", handle=handle, display_name=display_name, **kw)
    if status != "active":
        await store.set_status(rec["canonical_id"], status)
        rec = await store.get(rec["canonical_id"])
    return rec


def _payload_of(signed: dict) -> dict:
    return json.loads(_b64url_decode(signed["payload"]))


def _verify_with_public_key(signed: dict, public_pem: bytes) -> bool:
    """Verify the list the way taOSmd does: EdDSA over protected.payload."""
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(public_pem)
    payload_b64 = signed["payload"]
    for entry in signed["signatures"]:
        header = json.loads(_b64url_decode(entry["protected"]))
        if header.get("alg") != "EdDSA":
            continue
        try:
            key.verify(_b64url_decode(entry["signature"]), f"{entry['protected']}.{payload_b64}".encode())
            return True
        except Exception:
            continue
    return False


# ---------------------------------------------------------------------------
# The wire form and the signature
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_form_and_signature_check_with_the_public_key(store, keypair, tmp_path):
    priv, pub = keypair
    await _register(store, "taos-dev", display_name="Dev Agent")
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=lambda *a, **k: None,
    )
    signed = await sender.build()

    assert signed["v"] == 1
    payload = _payload_of(signed)
    assert payload["typ"] == "taos-a2a-names"
    assert payload["iss"] == "taos-registry"
    assert payload["aud"] == BUS
    assert "sub" not in payload  # a list must never carry sub (that makes a token)
    assert isinstance(payload["revision"], int) and payload["revision"] > 0
    assert isinstance(payload["agents"], list) and payload["agents"]
    agent = payload["agents"][0]
    assert agent["agent_id"] and not agent["agent_id"].startswith("@")
    assert "taos-dev" in agent["names"]
    # The permanent id always counts as a name.
    assert agent["agent_id"] in agent["names"]
    # The signature is a real EdDSA signature of the registry key.
    assert _verify_with_public_key(signed, pub)
    # A different key does not verify.
    _other_priv, other_pub = load_or_create_signing_keypair(tmp_path / "keys2")
    assert not _verify_with_public_key(signed, other_pub)


@pytest.mark.asyncio
async def test_an_agent_token_is_not_a_list_and_a_list_is_not_a_token(store, keypair):
    priv, pub = keypair
    await _register(store, "taos-dev")
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=lambda *a, **k: None,
    )
    signed = await sender.build()

    # The list is a JWS object, not a compact token: verify_registry_token needs
    # three dot-separated parts and refuses anything else.
    with pytest.raises(ValueError):
        verify_registry_token(json.dumps(signed), pub)

    # A compact agent token is not a list either: it has no typ/aud/agents.
    token = mint_registry_token("ann-2026", priv, user_id="u1", framework="test")
    parts = token.split(".")
    assert len(parts) == 3
    token_payload = json.loads(_b64url_decode(parts[1]))
    assert token_payload.get("typ") != "taos-a2a-names"
    assert "agents" not in token_payload


# ---------------------------------------------------------------------------
# The collision rule: a name that is another agent's permanent id is left out
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_removed_agent_id_is_gone_and_a_name_colliding_with_it_is_left_out(store, keypair, caplog):
    priv, _pub = keypair
    removed = await _register(store, "ghost", status="revoked")
    # An active agent whose HANDLE equals the removed agent's permanent id.
    await _register(store, removed["canonical_id"], display_name="Impersonator")

    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        sender = a2a_names.NameListSender(
            registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
            http_post=lambda *a, **k: None,
        )
        signed = await sender.build()
    payload = _payload_of(signed)
    ids = {a["agent_id"] for a in payload["agents"]}
    names = {n for a in payload["agents"] for n in a["names"]}

    # The removed agent is not in the list at all.
    assert removed["canonical_id"] not in ids
    # The colliding handle was left out (the impersonator keeps its own id as a
    # name, but not the ghost's id as a handle).
    assert removed["canonical_id"] not in names
    # Logged once.
    assert sum(1 for r in caplog.records if "left out of the list" in r.getMessage()) == 1


@pytest.mark.asyncio
async def test_duplicate_display_name_is_left_out_not_a_400(store, keypair, caplog):
    priv, _ = keypair
    # Two active agents sharing one display name (handles are unique, display
    # names are not). The list must give the name to only one of them, so
    # taOSmd does not refuse it with "the name is given to two agents".
    await _register(store, "first-agent", display_name="Shared Name")
    await _register(store, "second-agent", display_name="Shared Name")
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        sender = a2a_names.NameListSender(
            registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
            http_post=lambda *a, **k: None,
        )
        signed = await sender.build()
    payload = _payload_of(signed)
    # Every normalised name maps to exactly one agent.
    owner: dict[str, str] = {}
    for agent in payload["agents"]:
        for n in agent["names"]:
            norm = n.lstrip("@").casefold()
            assert norm not in owner or owner[norm] == agent["agent_id"], (
                f"name {n!r} given to two agents"
            )
            owner[norm] = agent["agent_id"]
    assert sum(1 for r in caplog.records if "already given to agent" in r.getMessage()) == 1


# ---------------------------------------------------------------------------
# Revision rules
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rename_sends_a_higher_revision(store, keypair):
    priv, _ = keypair
    rec = await _register(store, "old-name")
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=lambda *a, **k: None, clock=lambda: 1000,
    )
    first = _payload_of(await sender.build())
    assert first["revision"] == 1000
    await sender._deliver_ok(1000)

    # A rename: the list changes, the next revision must be higher.
    await store.update(rec["canonical_id"], handle="new-name")
    second = _payload_of(await sender.build())
    assert second["revision"] > first["revision"]


@pytest.mark.asyncio
async def test_restored_old_database_still_sends_a_higher_revision(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=lambda *a, **k: None, clock=lambda: 5000,
    )
    # No revision was ever sent: the first one is the clock.
    assert _payload_of(await sender.build())["revision"] == 5000

    # Simulate a restore from an old copy: the registry_meta row is gone, but
    # the agents are back. The next revision is still the clock, which is ahead.
    await store._db.execute("DELETE FROM registry_meta")
    await store._db.commit()
    after = _payload_of(await sender.build())
    assert after["revision"] == 5000  # clock again, ahead of any stale value


@pytest.mark.asyncio
async def test_clock_a_year_ahead_then_right_again(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    now = 1_000_000
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=lambda *a, **k: None, clock=lambda: now,
    )
    ahead = _payload_of(await sender.build())
    assert ahead["revision"] == now

    # The clock jumps a year ahead and a list with that revision is accepted, so
    # the registry records the high revision. When the clock is right again, the
    # next revision must still go forward: max(last + 1, now) = last + 1, because
    # the (now wrong, low) clock is behind the recorded revision. One wrong clock
    # must not lock out every later list.
    now += 365 * 24 * 3600
    await sender._deliver_ok(ahead["revision"] + 365 * 24 * 3600)
    now -= 365 * 24 * 3600  # the clock is right again
    after = _payload_of(await sender.build())
    recorded = ahead["revision"] + 365 * 24 * 3600
    assert after["revision"] == recorded + 1
    assert after["revision"] > now  # ahead of the corrected clock, by design


# ---------------------------------------------------------------------------
# The send policy against a stand-in (never the live bus)
# ---------------------------------------------------------------------------


class StandIn:
    """A stand-in taOSmd: records what it is sent, answers with a script."""

    def __init__(self, script):
        self.script = list(script)  # list of (status, body)
        self.received = []

    async def __call__(self, url, body):
        self.received.append((url, body))
        if self.script:
            return self.script.pop(0)
        return 200, {"revision": 1, "agents": 0, "changed": True}


@pytest.mark.asyncio
async def test_409_once_and_then_through(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn([(409, {"error": "holds a higher revision", "held_revision": 7777})])
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=standin, clock=lambda: 100,
    )
    outcome = await sender.send_once()
    assert outcome["status"] == "resent"
    assert len(standin.received) == 2  # the first send, then the resend
    # The resend carried a revision above the held one.
    resent = _payload_of(standin.received[1][1])
    assert resent["revision"] > 7777
    # The registry now records the revision that was accepted.
    assert await a2a_names.get_last_revision(store) == resent["revision"]


@pytest.mark.asyncio
async def test_400_logged_once_not_retried_until_the_list_changes(store, keypair, caplog):
    priv, _ = keypair
    await _register(store, "taos-dev")

    # A stand-in that always refuses with 400 (the list content is bad).
    async def refuse(url, body):
        return 400, {"error": "bad content"}

    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=refuse, clock=lambda: 100,
    )
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        first = await sender.send_once()
        second = await sender.send_once()  # same list: not logged again
    assert first["status"] == "refused"
    assert second["status"] == "refused"
    # Logged once for the same refused content, not on every send.
    assert sum(1 for r in caplog.records if "400" in r.getMessage()) == 1


@pytest.mark.asyncio
async def test_404_is_quiet(store, keypair, caplog):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn([(404, {"error": "not found"})])
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=standin, clock=lambda: 100,
    )
    with caplog.at_level(logging.INFO, logger="tinyagentos.a2a_names"):
        outcome = await sender.send_once()
    assert outcome["status"] == "no_route"
    assert not any(r.levelno >= logging.WARNING for r in caplog.records)


@pytest.mark.asyncio
async def test_taosmd_down_does_not_delay_start(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")

    async def down(url, body):
        raise ConnectionError("taOSmd is not up")

    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=down, clock=lambda: 100,
    )
    import time as _t

    start = _t.monotonic()
    outcome = await sender.send_once()  # one attempt, no retry inside send_once
    elapsed = _t.monotonic() - start
    assert outcome["status"] == "unreachable"
    assert elapsed < 1.0  # never blocks start


# ---------------------------------------------------------------------------
# Nothing secret in any log line
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_key_token_or_full_list_in_any_log_line(store, keypair, caplog):
    priv, pub = keypair
    await _register(store, "taos-dev", display_name="Dev Agent")
    standin = StandIn([(400, {"error": "nope"})])
    sender = a2a_names.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=standin, clock=lambda: 100,
    )
    with caplog.at_level(logging.DEBUG, logger="tinyagentos.a2a_names"):
        await sender.send_once()
    text = caplog.text
    # The private key, the public key, a token, and the full payload never appear.
    assert "PRIVATE" not in text
    assert "BEGIN PUBLIC" not in text
    assert priv.decode()[:40] not in text
    signed = await sender.build()
    assert signed["payload"] not in text  # the full base64 list is not logged
    assert "taos-dev" not in text  # not even an agent name leaks into a log line


# ---------------------------------------------------------------------------
# Migration v11: the registry_meta table (tsk-rgrmbh, the a2a name revision)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_table_added_on_an_existing_database_without_data_loss(tmp_path):
    """A registry DB created before registry_meta existed gains the table on
    the next init, with every pre-existing agent row intact, and the
    name-list revision starts as None (so the first list goes ahead by itself
    from the clock)."""
    from tinyagentos.agent_registry_store import AgentRegistryStore

    db_path = tmp_path / "meta_test.db"
    s1 = AgentRegistryStore(db_path)
    await s1.init()
    row = await s1.register(framework="openclaw", display_name="Survivor")
    await s1.close()

    s2 = AgentRegistryStore(db_path)
    await s2.init()
    after = await s2.get(row["canonical_id"])
    assert after["display_name"] == "Survivor"
    # The table exists and the revision reads as "never sent".
    assert await a2a_names.get_last_revision(s2) is None
    # And it can be written and read back.
    await a2a_names.set_last_revision(s2, 42)
    assert await a2a_names.get_last_revision(s2) == 42
    await s2.close()


@pytest.mark.asyncio
async def test_migration_is_idempotent(store):
    """Running the guarded migration twice is a no-op the second time."""
    await a2a_names.ensure_registry_meta(store._db)
    await a2a_names.ensure_registry_meta(store._db)  # second run: no error
    assert await a2a_names.get_last_revision(store) is None
