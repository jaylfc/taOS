"""Adopt a moved agent: give an imported registry row a working local agent.

``agent-registry import`` (agent_registry_transfer.py) brings a moved agent's
registry row to this controller with its canonical_id unchanged, but nothing
lists it (the Agents app and taOStalk read ``config.agents``) and it holds no
credential this controller signed. Adopting it, in one step:

1. writes the config entry with ``registry_canonical_id`` already set, so the
   start-up ``agent_owner`` migration finds the row and never mints a new id;
2. mints a registry JWT signed by THIS controller (at a fresh rotation cutoff,
   so nothing signed earlier for the id is accepted), the per-agent local
   token bound to (name, canonical_id), and a scoped LLM key;
3. adds the memory grants a deploy adds (``memory_read`` and ``memory:shelf``
   on the agent's own shelf).

Every refusal is checked before any write. The writes run in order with an
undo for each, and the config save is the last one, so a failure part way
leaves no entry, binding, key, grant or adoption record behind. The secrets
are returned once and never stored in plain text here (the LLM key lives in
the config entry, as for every deployed agent).
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Optional

from tinyagentos.agent_registry_store import (
    _slugify,
    mint_registry_token,
)
from tinyagentos.agent_registry_transfer import transfer_info
from tinyagentos.config import (
    _reserved_agent_slugs,
    _reserved_slugs_lock,
    normalize_agent,
    save_config_locked,
    slugify_agent_name,
)

logger = logging.getLogger(__name__)

DEPLOYED_ORIGIN = "taos-deployed"
SHELF_SCOPE = "memory:shelf"
MEMORY_READ_SCOPE = "memory_read"

ADOPTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_registry_adoption (
    canonical_id  TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    adopted_at    TEXT NOT NULL,
    adopted_by    TEXT NOT NULL DEFAULT ''
);
"""

# One adopt at a time: the checks and the claim must not interleave.
_adopt_lock = asyncio.Lock()


class AdoptError(Exception):
    """A refusal, with the HTTP status the route answers."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _holds(entries, cid: str) -> bool:
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        original = entry.get("original")
        if entry.get("registry_canonical_id") == cid or (
            isinstance(original, dict) and original.get("registry_canonical_id") == cid
        ):
            return True
    return False


async def _adoption_record(registry, cid: str) -> Optional[tuple]:
    db = registry._db
    async with registry._write_lock:
        await db.executescript(ADOPTION_SCHEMA)
    cur = await db.execute(
        "SELECT name, adopted_at FROM agent_registry_adoption WHERE canonical_id = ?", (cid,)
    )
    return await cur.fetchone()


async def _check(state, cid: str, name: str, actor_user_id: str) -> tuple[dict, dict, str]:
    """Every refusal, before any write. Returns (row, transfer, owner_id)."""
    registry, config = state.agent_registry, state.config
    row = await registry.get(cid)
    if row is None:
        raise AdoptError(404, f"{cid} is not in this controller's agent registry")
    moved = await transfer_info(registry, cid)
    if not moved.get("imported_from"):
        raise AdoptError(409, f"{cid} was not imported from another machine; "
                              "only a moved agent can be adopted")
    if moved.get("moved_to"):
        raise AdoptError(409, f"{cid} has moved on to {moved['moved_to']}")
    if row.get("origin") != DEPLOYED_ORIGIN:
        # Only a deployed agent's JWT is bound to its config entry (auth
        # middleware); a self-joined or service identity is not an agent we run.
        raise AdoptError(409, f"{cid} has origin {row.get('origin')!r}; only a "
                              f"{DEPLOYED_ORIGIN!r} agent can be adopted")
    if row.get("status") != "active":
        raise AdoptError(409, f"{cid} is {row.get('status')!r}, not active")
    if await _adoption_record(registry, cid) is not None:
        raise AdoptError(409, f"{cid} has already been adopted")
    if _holds(config.agents, cid) or _holds(getattr(config, "archived_agents", None), cid):
        raise AdoptError(409, f"a config or archived agent already holds {cid}")
    if not name or slugify_agent_name(name) != name:
        raise AdoptError(422, f"name {name!r} must be a lowercase slug "
                              "(letters, digits and hyphens); it is never renamed")
    await _check_name(registry, config, cid, name, row)
    owner_id = row.get("user_id") or ""
    if owner_id:
        if state.auth.get_user_by_id(owner_id) is None:
            raise AdoptError(409, f"{cid} is owned by {owner_id!r}, which is not a user on "
                                  "this controller; import it again with --owner-user-id")
    else:
        owner_id = actor_user_id or (state.auth.get_primary_user() or {}).get("id", "")
        if not owner_id:
            raise AdoptError(409, "no owner for the agent: this controller has no user yet")
    return row, moved, owner_id


async def _check_name(registry, config, cid: str, name: str, row: dict) -> None:
    """The name and the row's handle must not reach another agent."""
    if any(a.get("name") == name for a in config.agents) or name in _reserved_agent_slugs:
        raise AdoptError(409, f"the name {name!r} is held by another agent")
    for candidate in {name, row.get("handle") or ""} - {""}:
        holder = await registry.get_by_handle_normalised(candidate)
        if holder is not None and holder["canonical_id"] != cid:
            raise AdoptError(409, f"handle {_slugify(candidate)!r} is held by "
                                  f"{holder['canonical_id']}")
    slug_row = await registry.get_by_slug(name)
    if slug_row is not None and slug_row["canonical_id"] != cid:
        # taOStalk resolves a DM member by slug; two agents on one slug cross-wire.
        raise AdoptError(409, f"the name {name!r} resolves to {slug_row['canonical_id']}")


def build_entry(body: dict, row: dict, name: str) -> dict:
    """The config entry, shaped as a deploy writes it."""
    entry = normalize_agent({
        "name": name,
        "display_name": body.get("display_name") or row.get("display_name") or name,
        "host": body.get("host") or "",
        "color": body.get("color") or "#888888",
        "emoji": body.get("emoji") or None,
        "model": body.get("model"),
        "fallback_models": [m for m in body.get("fallback_models") or [] if m],
        "framework": body.get("framework") or row.get("framework") or "none",
        "can_read_user_memory": False,
    })
    entry["soul_md"] = body.get("soul_md") or ""
    entry["agent_md"] = body.get("agent_md") or ""
    entry["memory_plugin"] = body.get("memory_plugin")
    entry["memory_mode"] = body.get("memory_mode") or "both"
    entry["migrated_to_v2_personas"] = True
    entry["registry_canonical_id"] = row["canonical_id"]
    return entry


class _Undo:
    """Undo steps run newest first; an undo that fails is logged, never hidden."""

    def __init__(self) -> None:
        self._steps: list[tuple[str, Any]] = []

    def add(self, what: str, fn) -> None:
        self._steps.append((what, fn))

    async def run(self, cid: str) -> None:
        for what, fn in reversed(self._steps):
            try:
                result = fn()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:  # noqa: BLE001 - keep undoing the rest
                logger.exception("adopt %s: could not undo %s", cid, what)


async def _mint_llm_key(state, name: str, models: list[str]) -> str:
    proxy = getattr(state, "llm_proxy", None)
    key = await proxy.create_agent_key(name, models=models or None) if proxy else None
    if not key:
        raise AdoptError(500, "the per-agent LLM key could not be minted "
                              "(the local key store refused); nothing was adopted")
    return key


async def adopt_moved_agent(state, body: dict, actor_user_id: str) -> dict:
    """Adopt one imported row. Raises AdoptError; returns the secrets once."""
    cid = body["canonical_id"]
    async with _adopt_lock:
        # Default: the slug inside the canonical_id (strata-20261203-170323 -> strata).
        name = body.get("name") or _default_name(cid)
        row, moved, owner_id = await _check(state, cid, name, actor_user_id)
        async with _reserved_slugs_lock:
            if name in _reserved_agent_slugs:
                raise AdoptError(409, f"the name {name!r} is held by another agent")
            _reserved_agent_slugs.add(name)
        try:
            return await _write(state, body, row, moved, name, owner_id, actor_user_id)
        finally:
            _reserved_agent_slugs.discard(name)


def _default_name(cid: str) -> str:
    from tinyagentos.chat.orphan_reconcile import _CANONICAL_AGENT_ID_RE

    return _CANONICAL_AGENT_ID_RE.sub("", cid)


async def _write(state, body, row, moved, name, owner_id, actor_user_id) -> dict:
    cid = row["canonical_id"]
    registry, grants, config, auth = (
        state.agent_registry, state.agent_grants, state.config, state.auth)
    entry = build_entry(body, row, name)
    undo = _Undo()
    db = registry._db
    try:
        # The registry connection is shared: hold its write lock so another
        # writer's commit or rollback cannot land between execute and commit.
        async with registry._write_lock:
            await db.execute(
                "INSERT INTO agent_registry_adoption (canonical_id, name, adopted_at, adopted_by) "
                "VALUES (?, ?, ?, ?)",
                (cid, name, datetime.now(timezone.utc).isoformat(), actor_user_id or ""),
            )
            await db.commit()
        undo.add("adoption record", lambda: _forget_adoption(registry, cid))

        if entry["memory_mode"] != "framework":
            # Register the shelf with the memory service, as a deploy does.
            tm = getattr(state, "taosmd_agent_registry", None)
            if tm is not None and not tm.agent_exists(name):
                tm.register_agent(name)
                # Only the record is removed; its (new, empty) directory stays.
                undo.add("memory service record", lambda: tm.delete_agent(name))

        models = [m for m in [entry.get("model"), *entry["fallback_models"]] if m]
        llm_key = await _mint_llm_key(state, name, models)
        undo.add("llm key", lambda: state.llm_proxy.delete_agent_key(llm_key))
        entry["llm_key"] = llm_key

        if not any(g["scope"] == MEMORY_READ_SCOPE and not g.get("project_id")
                   for g in await grants.list_grants(cid)):
            await grants.add_grant(cid, MEMORY_READ_SCOPE)
            undo.add("memory_read grant", lambda: grants.revoke_grant(cid, MEMORY_READ_SCOPE))
        if entry["memory_mode"] != "framework":
            have = {g["shelf"] for g in await grants.list_shelf_grants(cid)
                    if g["scope"] == SHELF_SCOPE}
            if name not in have:
                await grants.add_shelf_grant(cid, SHELF_SCOPE, name)
                undo.add("shelf grant", lambda: grants.revoke_shelf_grant(cid, SHELF_SCOPE, name))

        local_token = auth.mint_agent_local_token(name, canonical_id=cid)
        undo.add("local token", lambda: auth.unbind_local_token_agent(name))

        token = await _mint_jwt(state, row, owner_id)

        if not row.get("user_id") and await registry.adopt_ownerless(cid, owner_id):
            undo.add("owner", lambda: _clear_owner(registry, cid, owner_id))
        # No await between the last check and the append: re-check here.
        if any(a.get("name") == name for a in config.agents) or _holds(config.agents, cid):
            raise AdoptError(409, f"{name!r} or {cid} was taken while adopting")
        config.agents.append(entry)
        undo.add("config entry", lambda: _drop_entry(config, entry))
        await save_config_locked(config, config.config_path)
    except AdoptError:
        await undo.run(cid)
        raise
    except Exception as exc:
        logger.exception("adopt %s failed; undoing", cid)
        await undo.run(cid)
        raise AdoptError(500, f"adopt failed ({type(exc).__name__}); nothing was adopted") from exc
    logger.warning("adopted moved agent %s as %r (imported from %r) by %r",
                   cid, name, moved.get("imported_from", ""), actor_user_id or "local-token")
    return {
        "canonical_id": cid,
        "name": name,
        "imported_from": moved.get("imported_from", ""),
        "token": token,
        "local_token": local_token,
        "llm_key": llm_key,
    }


async def _mint_jwt(state, row: dict, owner_id: str) -> str:
    """A registry JWT signed here, born at a fresh rotation cutoff.

    The cutoff is not moved back if a later step fails: no token for this id
    signed by this controller exists before adopt, so nothing is lost.
    """
    cid = row["canonical_id"]
    private_pem, _public = state.agent_registry_keypair
    target = max(int(time.time()) + 1, int(row.get("token_min_iat") or 0) + 1)
    updated = await state.agent_registry.bump_token_min_iat(cid, target)
    cutoff = int((updated or {}).get("token_min_iat") or target)
    return mint_registry_token(cid, private_pem, user_id=owner_id,
                               framework=row.get("framework", ""), iat=cutoff)


async def _forget_adoption(registry, cid: str) -> None:
    async with registry._write_lock:
        await registry._db.execute(
            "DELETE FROM agent_registry_adoption WHERE canonical_id = ?", (cid,))
        await registry._db.commit()


async def _clear_owner(registry, cid: str, owner_id: str) -> None:
    async with registry._write_lock:
        await registry._db.execute(
            "UPDATE agent_registry SET user_id = '' WHERE canonical_id = ? AND user_id = ?",
            (cid, owner_id))
        await registry._db.commit()


async def _drop_entry(config, entry: dict) -> None:
    if entry in config.agents:
        config.agents.remove(entry)
        await save_config_locked(config, config.config_path)
