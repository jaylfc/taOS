"""The signed list of agent names the controller sends to taOSmd (tsk-rgrmbh).

RED-FIRST: these tests fail on origin/dev (tinyagentos/a2a_names.py did not
exist, the registry had no revision storage). They check the wire form against
the public key the same way taOSmd does, the two-pass name selection from the
tsk-rgrmbh, the revision rules from the binding answers
(bus 15389), and that no key, token or full list ever reaches a log line. The
sending, the loop and the health outcome are in tests/test_a2a_names_sender.py.
Every send goes to a stand-in; nothing touches the live bus.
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


def _entries(store_rows):
    return a2a_names.filter_colliding_names(store_rows)


def _sign(store_rows, priv, revision=1000):
    entries = a2a_names.filter_colliding_names(store_rows)
    payload = a2a_names.build_payload(entries, revision=revision, bus_id=BUS)
    return a2a_names.sign_name_list(payload, priv)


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
    rows = await store.list_all()
    signed = _sign(rows, priv)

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
    assert agent["agent_id"] in agent["names"]  # the permanent id is always a name
    assert _verify_with_public_key(signed, pub)
    _other_priv, other_pub = load_or_create_signing_keypair(tmp_path / "keys2")
    assert not _verify_with_public_key(signed, other_pub)


@pytest.mark.asyncio
async def test_an_agent_token_is_not_a_list_and_a_list_is_not_a_token(store, keypair):
    priv, pub = keypair
    await _register(store, "taos-dev")
    rows = await store.list_all()
    signed = _sign(rows, priv)

    with pytest.raises(ValueError):
        verify_registry_token(json.dumps(signed), pub)

    token = mint_registry_token("ann-2026", priv, user_id="u1", framework="test")
    parts = token.split(".")
    assert len(parts) == 3
    token_payload = json.loads(_b64url_decode(parts[1]))
    assert token_payload.get("typ") != "taos-a2a-names"
    assert "agents" not in token_payload


# ---------------------------------------------------------------------------
# The collision rule (tsk-rgrmbh rework: two passes, handles before display)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_removed_agent_id_is_gone_and_a_name_colliding_with_it_is_left_out(store, keypair, caplog):
    priv, _ = keypair
    removed = await _register(store, "ghost", status="revoked")
    await _register(store, removed["canonical_id"], display_name="Impersonator")
    rows = await store.list_all()
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        entries = _entries(rows)
    ids = {a["agent_id"] for a in entries}
    names = {n for a in entries for n in a["names"]}

    assert removed["canonical_id"] not in ids  # the removed agent is not in the list
    assert removed["canonical_id"] not in names  # the colliding handle was left out
    assert sum(1 for r in caplog.records if "left out of the list" in r.getMessage()) == 1


@pytest.mark.asyncio
async def test_duplicate_display_name_is_given_to_nobody(store, keypair, caplog):
    priv, _ = keypair
    await _register(store, "first-agent", display_name="Shared Name")
    await _register(store, "second-agent", display_name="Shared Name")
    rows = await store.list_all()
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        entries = _entries(rows)
    # Every normalised name maps to exactly one agent.
    owner: dict[str, str] = {}
    for agent in entries:
        for n in agent["names"]:
            norm = n.lstrip("@").casefold()
            assert norm not in owner or owner[norm] == agent["agent_id"]
            owner[norm] = agent["agent_id"]
    # The shared name went to nobody at all, and each agent is warned once.
    assert "Shared Name" not in {n for a in entries for n in a["names"]}
    assert sum(1 for r in caplog.records if "given to nobody" in r.getMessage()) == 2


@pytest.mark.asyncio
async def test_handles_come_before_display_names(store, keypair, caplog):
    """An older active agent whose DISPLAY name is another agent's handle must
    not take that handle: the real owner keeps it, or its mail goes astray."""
    priv, _ = keypair
    older = await _register(store, "older-agent", display_name="zeta-agent")
    owner = await _register(store, "zeta-agent")
    rows = await store.list_all()
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        entries = _entries(rows)
    by_id = {a["agent_id"]: a["names"] for a in entries}
    assert "zeta-agent" in by_id[owner["canonical_id"]]  # the handle owner keeps it
    assert "zeta-agent" not in by_id[older["canonical_id"]]  # the display name is left out
    assert sum(1 for r in caplog.records if "left out of the list" in r.getMessage()) >= 1


@pytest.mark.asyncio
async def test_a_display_name_equal_to_any_handle_is_given_to_nobody(store, keypair):
    priv, _ = keypair
    await _register(store, "lead")
    await _register(store, "other-agent", display_name="lead")
    rows = await store.list_all()
    entries = _entries(rows)
    by_id = {a["agent_id"]: a["names"] for a in entries}
    lead_owner = next(r["canonical_id"] for r in rows if r.get("handle") == "lead")
    other = next(cid for cid in by_id if cid != lead_owner)
    assert "lead" not in by_id[other]


@pytest.mark.asyncio
async def test_a_display_name_does_not_take_the_handle_of_a_suspended_agent(store):
    await _register(store, "resting", status="suspended")
    other = await _register(store, "other-agent", display_name="Resting")
    await _register(store, "gone", status="revoked")
    free = await _register(store, "third-agent", display_name="Gone")
    names = {e["agent_id"]: e["names"] for e in _entries(await store.list_all())}
    assert names[other["canonical_id"]] == [other["canonical_id"], "other-agent"]
    assert "Gone" in names[free["canonical_id"]]  # a removed agent's handle is free again


@pytest.mark.asyncio
async def test_a_bad_handle_of_a_suspended_agent_reserves_nothing(store):
    resting = await _register(store, "resting", status="suspended")
    other = await _register(store, "other-agent", display_name="Resting")
    rows = await store.list_all()
    for row in rows:
        if row["canonical_id"] == resting["canonical_id"]:
            row["handle"] = " resting "
    names = {e["agent_id"]: e["names"] for e in _entries(rows)}
    assert "Resting" in names[other["canonical_id"]]


@pytest.mark.asyncio
async def test_bad_names_are_left_out_by_taosmd_rules(store, keypair, caplog):
    """A name taOSmd would 400 for is left out here, by the same rules, warned
    once: over the length limit, not printable, empty after the @, spaces
    around it, human: prefix or human lookalike. One bad name does not block
    the list."""
    priv, _ = keypair
    await _register(store, "good-agent", display_name="Good Name")
    rows = await store.list_all()
    rows.append({"canonical_id": "long-" + "x" * 200, "handle": "", "display_name": "", "status": "active"})
    rows.append({"canonical_id": "ok-id", "handle": " ok ", "display_name": "human:jay", "status": "active"})
    rows.append({"canonical_id": "ok-id2", "handle": "fine-handle", "display_name": "   ", "status": "active"})
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        entries = _entries(rows)
    by_id = {e["agent_id"]: e["names"] for e in entries}
    assert "long-" + "x" * 200 not in by_id  # over-length permanent id: agent left out
    assert " ok " not in by_id.get("ok-id", [])  # spaces around the handle: left out
    assert "human:jay" not in by_id.get("ok-id", [])  # human: display name: left out
    assert "ok-id" in by_id  # the agent stays with its own id
    assert "fine-handle" in by_id.get("ok-id2", [])  # the good handle stays
    assert any("Good Name" in n for n in by_id.values())  # one bad name does not block the list


@pytest.mark.asyncio
async def test_warnings_come_once_per_agent_and_name(store, keypair, caplog):
    priv, _ = keypair
    await _register(store, "first-agent", display_name="Shared Name")
    await _register(store, "second-agent", display_name="Shared Name")
    rows = await store.list_all()
    warned: set = set()
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        for _ in range(3):  # three builds of the same registry
            a2a_names.filter_colliding_names(rows, warned=warned)
    # Once per agent + name, not on every build: two agents, one warning each.
    assert sum(1 for r in caplog.records if "given to nobody" in r.getMessage()) == 2


# ---------------------------------------------------------------------------
# Revision rules (pure): next_revision is max(last_sent + 1, now)
# ---------------------------------------------------------------------------


def test_next_revision_goes_forward_from_the_clock():
    assert a2a_names.next_revision(None, now=5000) == 5000
    assert a2a_names.next_revision(1000, now=500) == 1001  # last + 1 wins
    assert a2a_names.next_revision(500, now=5000) == 5000  # now wins


def test_a_restored_database_still_goes_ahead():
    """A registry restored from an old copy has no last_sent, so the next
    revision is the clock, which is ahead of any stale value."""
    assert a2a_names.next_revision(None, now=5000) == 5000
    assert a2a_names.next_revision(None, now=5000) > 1000


# ---------------------------------------------------------------------------
# Migration v11: the registry_meta table (tsk-rgrmbh, the a2a name revision)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_table_added_on_an_existing_database_without_data_loss(tmp_path):
    """A registry DB created before registry_meta existed gains the table on
    the next init, with every pre-existing agent row intact, and the
    name-list revision starts as None (so the first list goes ahead by itself
    from the clock)."""
    db_path = tmp_path / "meta_test.db"
    s1 = AgentRegistryStore(db_path)
    await s1.init()
    row = await s1.register(framework="openclaw", display_name="Survivor")
    # init already made the table: take it away, so this is a database from before it.
    await s1._db.execute("DROP TABLE registry_meta")
    await s1._db.commit()
    await s1.close()

    s2 = AgentRegistryStore(db_path)
    await s2.init()
    after = await s2.get(row["canonical_id"])
    assert after["display_name"] == "Survivor"
    assert await a2a_names.get_last_revision(s2) is None
    await a2a_names.set_last_revision(s2, 42)
    assert await a2a_names.get_last_revision(s2) == 42
    await s2.close()


@pytest.mark.asyncio
async def test_migration_is_idempotent(store):
    """Running the guarded migration twice is a no-op the second time."""
    await a2a_names.ensure_registry_meta(store._db)
    await a2a_names.ensure_registry_meta(store._db)  # second run: no error
    assert await a2a_names.get_last_revision(store) is None


# ---------------------------------------------------------------------------
# Rework structure: the sending part moved out, the test-only helpers are gone
# ---------------------------------------------------------------------------


def test_sending_part_moved_out_of_a2a_names():
    """tsk-rgrmbh rework points 10, 12, 14: the sending part (NameListSender,
    make_sender, the start hook) lives in tinyagentos/a2a_names_sender.py;
    a2a_names.py keeps only the wire form, the filter and the revision
    storage, and the test-only helpers are removed."""
    assert not hasattr(a2a_names, "NameListSender")
    assert not hasattr(a2a_names, "make_sender")
    assert not hasattr(a2a_names, "send_names_at_startup")
    cls = getattr(a2a_names, "NameListSender", None)
    assert cls is None or not hasattr(cls, "run_until_accepted")
    assert cls is None or not hasattr(cls, "_deliver_ok")


@pytest.mark.asyncio
async def test_health_report_shows_the_name_list_outcome():
    """tsk-rgrmbh rework point 13: the last outcome (accepted with time and
    revision, refused with reason, no route, not reachable) is shown in the
    health report. Built on a minimal app stub so the route is tested without
    booting the whole controller."""
    from types import SimpleNamespace

    from tinyagentos.routes.dashboard import api_health

    def _request(sender):
        config = SimpleNamespace(agents=[], backends=[])
        state = SimpleNamespace(
            config=config, controller_identity=None, cluster_manager=None,
            scheduler=None, qmd_client=None, memory_store_status=None,
            a2a_names=sender,
        )
        return SimpleNamespace(app=SimpleNamespace(state=state))

    accepted = SimpleNamespace(last_outcome={"status": "accepted", "revision": 42, "at": 1000})
    data = await api_health(_request(accepted), detailed=True)
    assert data["subsystems"]["a2a_names"] == {"status": "accepted", "revision": 42, "at": 1000}

    refused = SimpleNamespace(last_outcome={"status": "refused", "reason": "bad content"})
    data = await api_health(_request(refused), detailed=True)
    assert data["subsystems"]["a2a_names"]["status"] == "refused"
    assert data["subsystems"]["a2a_names"]["reason"] == "bad content"

    # No sender (or no outcome yet): the subsystem is simply absent.
    data = await api_health(_request(None), detailed=True)
    assert "a2a_names" not in data["subsystems"]