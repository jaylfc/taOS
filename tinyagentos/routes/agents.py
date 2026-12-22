from __future__ import annotations

import asyncio
import json
import logging
import math
import secrets
import time
import uuid
from collections import OrderedDict

import taosmd.agents as tm_agents
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.agent_controller_listener import agent_controller_live_port
from tinyagentos.agent_db import find_agent
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.agent_token_auth import _get_grants_store, _get_keypair
from tinyagentos.auth_context import (
    CurrentUser,
    current_user,
    require_admin,
    require_agent_owner_or_admin,
    resolve_agent_owner,
)
from tinyagentos.config import (
    _reserved_agent_slugs,
    _reserved_slugs_lock,
    release_agent_slug,
    reserve_agent_slug,
    save_config_locked,
    slugify_agent_name,
    validate_agent_name,
)
from tinyagentos.llm_gateway.cutover import llm_gateway_live_port, llm_gateway_models_check
from tinyagentos.routes import (
    agent_archive,
    agent_deploy,
    agent_import,
)
from tinyagentos.routes.agent_targets import agent_container_target

logger = logging.getLogger(__name__)

EXPORT_VERSION = 1

router = APIRouter()


class AgentCreate(BaseModel):
    name: str
    host: str
    qmd_index: str
    color: str = "#888888"
    can_read_user_memory: bool = False


class AgentUpdate(BaseModel):
    host: str | None = None
    qmd_index: str | None = None
    color: str | None = None
    emoji: str | None = None
    can_read_user_memory: bool | None = None


class IdempotencyCache:
    """In-flight request deduplication cache keyed by Idempotency-Key.

    ``try_reserve(key)`` returns ``("proceed", event)`` when this caller
    should do the work, or ``("wait", event)`` when another caller is
    already handling this key — the caller should ``await event.wait()``
    and then call ``get(key)`` for the cached result.

    ``set(key, status_code, result)`` stores the response and fires the event so all
    waiters can proceed.

    This closes the race in the naive get-then-set pattern where
    ``cache.get()`` releases the lock before the write, letting a
    concurrent retry with the same Idempotency-Key create a duplicate.
    """

    _TTL_SECONDS: float = 3600.0  # cached results expire after 1 hour
    _MAX_SIZE: int = 1000         # LRU cap; oldest completed entry evicted first

    def __init__(self) -> None:
        # Values: (event, (status_code, body) | None, inserted_at)
        self._entries: OrderedDict[str, tuple[asyncio.Event, tuple[int, dict] | None, float]] = OrderedDict()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_expired(self, inserted_at: float) -> bool:
        return (time.monotonic() - inserted_at) >= self._TTL_SECONDS

    def _evict_if_needed(self) -> None:
        """Drop the oldest *completed* entry when over the size cap."""
        while len(self._entries) >= self._MAX_SIZE:
            # Walk from the front (oldest) and evict the first completed entry.
            # In-flight entries (event not set) are skipped so we never pull
            # the rug out from under a waiter.
            for k, (ev, _res, _ts) in self._entries.items():
                if ev.is_set():
                    del self._entries[k]
                    break
            else:
                # All remaining entries are in-flight; nothing safe to evict.
                break

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def try_reserve(self, key: str) -> tuple[str, asyncio.Event]:
        """Attempt to reserve *key*.

        Returns ``("proceed", event)`` when this caller owns the key
        and should perform the work.

        Returns ``("wait", event)`` when another caller already reserved
        the key — await ``event.wait()`` and call ``get()`` for the
        result.
        """
        entry = self._entries.get(key)
        if entry is not None:
            ev, _res, inserted_at = entry
            # Treat TTL-expired *completed* entries as absent so a fresh
            # request doesn't get a stale cached result.
            if ev.is_set() and self._is_expired(inserted_at):
                del self._entries[key]
            else:
                # Move to end (most-recently-used) so LRU eviction keeps
                # frequently retried keys alive longest.
                self._entries.move_to_end(key)
                return ("wait", ev)

        self._evict_if_needed()
        event = asyncio.Event()
        self._entries[key] = (event, None, time.monotonic())
        return ("proceed", event)

    def set(self, key: str, status_code: int, result: dict) -> None:
        """Store *result* with *status_code* and wake all waiters on *key*."""
        entry = self._entries.get(key)
        if entry is None:
            self._evict_if_needed()
            event = asyncio.Event()
            event.set()
            self._entries[key] = (event, (status_code, result), time.monotonic())
            return
        event, _, inserted_at = entry
        self._entries[key] = (event, (status_code, result), inserted_at)
        self._entries.move_to_end(key)
        event.set()

    def get(self, key: str) -> tuple[int, dict] | None:
        """Return the cached ``(status_code, body)`` for *key*, or ``None``.

        Returns ``None`` for unknown or TTL-expired keys.
        """
        entry = self._entries.get(key)
        if entry is None:
            return None
        ev, result, inserted_at = entry
        if ev.is_set() and self._is_expired(inserted_at):
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return result

    def release(self, key: str) -> None:
        """Unblock any waiters on *key* without storing a useful result.

        Call this in a ``finally`` block so that an unexpected exception
        never leaves the event unset and waiters hanging indefinitely.
        When ``set()`` was never called, the key is removed so a retry
        can execute the handler again instead of receiving 503 for the
        TTL duration.  No-op when the event is already set.
        """
        entry = self._entries.get(key)
        if entry is not None:
            ev, _res, _ts = entry
            if not ev.is_set():
                ev.set()
                del self._entries[key]


def _public_agent(agent: dict) -> dict:
    """An agent dict as a read returns it: without ``llm_key``.

    ``llm_key`` is the agent's bearer credential (``_resolve_agent_by_bearer``),
    so a response carrying it lets the reader act as the agent. No UI reads it
    and an import re-mints it, so no caller loses anything.
    """
    return {k: v for k, v in agent.items() if k != "llm_key"}


async def _require_agent_access(
    request: Request, name: str, user: CurrentUser = Depends(current_user)
) -> None:
    """Only the agent's owner, an admin, or the agent itself may read it.

    A per-agent local token maps to the admin user, so it is fenced to its own
    agent first (same rule as the agent workspace routes).
    """
    bound = getattr(request.state, "agent_name", None)
    if bound and bound != name:
        raise HTTPException(status_code=403, detail="forbidden")
    await require_agent_owner_or_admin(request, user, name)


async def _visible_to_caller(
    request: Request, entries: list[dict], owner_key, *, exact: bool = False
) -> list[dict]:
    """Every entry for an admin or the local token; a member sees only their own.

    Ownership is the registry's, as in ``require_agent_owner_or_admin``, so an
    agent the registry cannot attribute is listed to admins only. *owner_key*
    maps an entry to the id the registry is asked about. A per-agent local
    token is marked admin, so it is fenced to its own agent first; archive
    entries carry no top-level ``name``, so it sees none of them. *exact* is
    ``resolve_agent_owner``'s: *owner_key* yields a canonical id.
    """
    bound = getattr(request.state, "agent_name", None)
    if bound:
        return [e for e in entries if e.get("name") == bound]
    if getattr(request.state, "is_admin", False) or getattr(request.state, "via", None) == "local_token":
        return list(entries)
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return []
    return [
        e for e in entries
        if await resolve_agent_owner(request, owner_key(e) or "", exact=exact) == uid
    ]


def _archived_registry_id(entry: dict) -> str:
    """The registry id that owns an archive entry.

    The entry ``id`` is the agent's config id, which the registry does not
    know, and the slug can be reused by a later agent, so only the canonical
    id saved at deploy counts. An entry without one is admin-only.
    """
    original = entry.get("original")
    return (original.get("registry_canonical_id") or "") if isinstance(original, dict) else ""


def _archive_owner_id(request: Request, archive_id: str) -> str:
    """``_archived_registry_id`` of the archive entry *archive_id*, or ``""``.

    A per-agent local token is marked admin, which would skip the ownership
    check, and an agent has no business restoring or purging an archive.
    """
    if getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=403, detail="forbidden")
    entry = next((a for a in request.app.state.config.archived_agents if a.get("id") == archive_id), None)
    return _archived_registry_id(entry) if entry else ""


@router.get("/api/agents")
async def list_agents(request: Request, include_guests: bool = False):
    """List the configured agents the caller may see.

    With ``include_guests=1`` also append registry guest agents (active rows
    holding a ``chat_session`` grant) whose name does not collide with a
    config agent. A per-agent local token sees no guests. Default output is
    unchanged.
    """
    configured = request.app.state.config.agents
    agents = await _visible_to_caller(request, configured, lambda a: a.get("name"))
    agents = [_public_agent(a) for a in agents]
    if not include_guests or getattr(request.state, "agent_name", None):
        return agents
    from tinyagentos.chat.guest_agents import list_guests
    taken = {a.get("name") for a in configured}
    guests = [g for g in await list_guests(request.app.state) if g["name"] not in taken]
    return [*agents, *guests]


@router.get("/api/agents/containers")
async def list_agent_containers(request: Request):
    """List live LXC container status for the agent containers the caller may see.

    One listing: the controller's own incus plus every enrolled worker's,
    fetched in parallel (see ``agent_listing``). A record's machine decides
    which container is its own, so a name on two machines gives two rows and
    an action never hits the wrong one. A machine that does not answer shows
    its agents as ``unreachable``, never missing and never "stopped".
    """
    from tinyagentos.routes.agent_listing import list_agent_containers_all

    listing = await list_agent_containers_all(request.app.state.config)
    bound = getattr(request.state, "agent_name", None)
    if bound or not (getattr(request.state, "is_admin", False) or getattr(request.state, "via", None) == "local_token"):
        if bound:
            # A per-agent token is fenced to that one record, and a name that
            # exists on two machines resolves to the record's machine only.
            owner = next(
                (a for a in request.app.state.config.agents
                 if isinstance(a, dict) and a.get("name") == bound),
                None,
            )
            machine = (owner or {}).get("remote") or "local"
            listing.rows = [c for c in listing.rows if c.agent_name == bound and c.machine == machine]
        else:
            visible = {
                a.get("name")
                for a in await _visible_to_caller(request, request.app.state.config.agents, lambda a: a.get("name"))
            }
            listing.rows = [c for c in listing.rows if c.agent_name in visible]
    # When the agent's config records the Incus project its container was
    # created in (incus_project), keep only the container from that project;
    # when it records none, the name match above is the whole story. Two
    # projects can each hold a taos-agent-<name> on one machine, and name
    # alone cannot tell them apart. The pin is per (name, machine), so a
    # remote record with its own project is not filtered against a local one.
    projects = {
        (a.get("name"), a.get("remote") or "local"): a.get("incus_project")
        for a in request.app.state.config.agents
        if isinstance(a, dict)
    }
    if projects:
        listing.rows = [
            c for c in listing.rows
            if projects.get((c.agent_name, c.machine)) in (None, c.project)
        ]
    by_name_machine = {
        (a.get("name"), a.get("remote") or "local"): a
        for a in request.app.state.config.agents
        if isinstance(a, dict)
    }
    rows = []
    for c in listing.rows:
        agent = by_name_machine.get((c.agent_name, c.machine), {})
        rows.append({
            "name": c.name,
            "agent_name": c.agent_name,
            "display_name": agent.get("display_name") or c.agent_name,
            "system_id": agent.get("id"),
            "status": c.status,
            "ip": c.ip,
            "memory_limit_mb": c.memory_mb,
            "memory_usage_mb": c.memory_usage_mb,
            "cpu_limit_cores": c.cpu_cores,
            "cpu_usage": c.cpu_usage,
            "memory_mb": c.memory_mb,
            "cpu_cores": c.cpu_cores,
            "machine": c.machine,
            "container": c.name,
            "project": c.project or agent.get("incus_project"),
            "storage_pool": c.storage_pool,
        })
    return rows


@router.get("/api/agents/archived")
async def list_archived_agents(request: Request):
    config = request.app.state.config
    entries = await _visible_to_caller(request, config.archived_agents, _archived_registry_id, exact=True)
    return [
        {**e, "original": _public_agent(e["original"])} if isinstance(e.get("original"), dict) else e
        for e in entries
    ]


def _resolve_agent_by_bearer(request: Request) -> dict | None:
    """Return the agent whose llm_key matches the Authorization: Bearer token.

    Returns None if the header is missing/malformed or no agent matches.
    """
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    token = auth[7:]
    if not token:
        return None
    config = request.app.state.config
    return next(
        (
            a for a in config.agents
            if a.get("llm_key") is not None
            and secrets.compare_digest(a["llm_key"], token)
        ),
        None,
    )


@router.get("/api/agents/me/models")
async def agent_get_own_models(request: Request):
    """Return the calling agent's permitted model set (authed by its LiteLLM key)."""
    agent = _resolve_agent_by_bearer(request)
    if agent is None:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    permitted = [m for m in (agent.get("permitted_models") or [agent.get("model")]) if m]
    return {"permitted": permitted, "current": agent.get("model")}


class AgentSelfModelUpdate(BaseModel):
    model: str


@router.post("/api/agents/me/model")
async def agent_set_own_model(request: Request, body: AgentSelfModelUpdate):
    """Move the calling agent's active primary within its permitted set (authed by its LiteLLM key)."""
    agent = _resolve_agent_by_bearer(request)
    if agent is None:
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    model = body.model
    permitted = [m for m in (agent.get("permitted_models") or [agent.get("model")]) if m]
    if model not in permitted:
        return JSONResponse(
            {"error": f"model '{model}' is not in this agent's permitted set", "permitted": permitted},
            status_code=403,
        )

    agent["model"] = model
    config = request.app.state.config
    await save_config_locked(config, config.config_path)
    return {"status": "updated", "current": model}


def _reject_non_chat_model(model_id: str):
    """Reject a non-chat model being assigned as an agent's chat model.

    An embedding or reranker model cannot do chat completion, so assigning it
    as an agent's model produces undefined, looping output instead of a reply
    (reported by @mandresve in #1740, where a 0.6B embedding model was
    selectable as an agent model and generated endless "analysis" text).
    Returns a 400 JSONResponse to hand back, or None when the model is
    chat-capable and may be assigned.
    """
    from tinyagentos.litellm_config import _is_embedding_model

    if model_id and _is_embedding_model(model_id):
        return JSONResponse(
            {
                "error": (
                    f"'{model_id}' is an embedding model and cannot be used as an "
                    "agent chat model. Choose a chat-capable model."
                ),
                "model": model_id,
                "reason": "not_chat_capable",
            },
            status_code=400,
        )
    return None


RECOMMENDED_AGENT_CONTEXT = 8192


def _small_context_warning(registry, model_id: str) -> str | None:
    """Advisory when a model's context window is too small for the agent harness.

    The agent system prompt plus tool definitions are large (order of 10k
    tokens), so a model with a small context window (e.g. a 4096-token RK
    model) receives a truncated prompt and can degenerate into looping or
    off-topic output rather than a coherent reply (#1740). Returns a warning
    string, or None when the context is adequate or unknown (a cloud or
    aliased model has no local manifest to read a context window from). This
    is advisory only and must never block or break an assignment.
    """
    try:
        from tinyagentos.cluster.model_resolver import _find_model_manifest

        manifest = _find_model_manifest(registry, model_id)
        ctx = int(getattr(manifest, "context_window", 0) or 0) if manifest else 0
    except Exception:  # noqa: BLE001 - an advisory must never break assignment
        return None
    if 0 < ctx < RECOMMENDED_AGENT_CONTEXT:
        return (
            f"'{model_id}' has a {ctx}-token context window, smaller than the "
            f"{RECOMMENDED_AGENT_CONTEXT} tokens recommended for agent use. The "
            "agent system prompt may be truncated, which can cause looping or "
            "off-topic output. Consider a model with a larger context window."
        )
    return None


@router.get("/api/agents/{name}/deploy-status", dependencies=[Depends(_require_agent_access)])
async def get_deploy_status(request: Request, name: str):
    """Get the background deploy task status for an agent."""
    deploy_tasks = request.app.state.deploy_tasks
    task = deploy_tasks.get(name)
    if task is None:
        return JSONResponse({"error": f"No deploy task found for '{name}'"}, status_code=404)
    if isinstance(task.get("result"), dict):
        task = {**task, "result": _public_agent(task["result"])}
    return task


@router.get("/api/agents/{name}", dependencies=[Depends(_require_agent_access)])
async def get_agent_endpoint(request: Request, name: str):
    """Get agent details by name."""
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    return _public_agent(agent)


@router.post("/api/agents", dependencies=[Depends(require_admin)])
async def add_agent(request: Request, body: AgentCreate):
    """Add a new agent to the configuration.

    The user-supplied name is stored verbatim as ``display_name`` for UI
    purposes and slugified into ``name`` for container and path safety.
    If the slug collides with an existing agent, a numeric suffix is
    appended until it's unique.
    """
    # --- Idempotency guard ---
    idempotency_cache = getattr(request.app.state, "idempotency_cache", None)
    idempotency_key = request.headers.get("Idempotency-Key")
    # Scope the cache key by endpoint so /api/agents and /api/agents/deploy
    # cannot collide even when the client reuses the same header value.
    scoped_key = (
        f"{request.method}:{request.url.path}:{idempotency_key}"
        if idempotency_key
        else None
    )
    if scoped_key and idempotency_cache is not None:
        mode, event = idempotency_cache.try_reserve(scoped_key)
        if mode == "wait":
            await event.wait()
            cached = idempotency_cache.get(scoped_key)
            if cached is None:
                return JSONResponse({"error": "concurrent request failed"}, status_code=503)
            status, body = cached
            return JSONResponse(body, status_code=status)

    # Wrap so any unexpected exception still unblocks idempotency waiters.
    try:
        config = request.app.state.config
        display_name = body.name.strip()
        name_error = validate_agent_name(display_name)
        if name_error:
            err = {"error": name_error}
            if scoped_key and idempotency_cache is not None:
                idempotency_cache.set(scoped_key, 400, err)
            return JSONResponse(err, status_code=400)

        try:
            unique_slug = await reserve_agent_slug(config, display_name)
        except ValueError as e:
            err = {"error": str(e)}
            if scoped_key and idempotency_cache is not None:
                idempotency_cache.set(scoped_key, 400, err)
            return JSONResponse(err, status_code=400)

        try:
            agent = body.model_dump()
            agent["name"] = unique_slug
            agent["display_name"] = display_name
            config.agents.append(agent)
            await save_config_locked(config, config.config_path)
            result = {"status": "created", "name": unique_slug, "display_name": display_name}
            if scoped_key and idempotency_cache is not None:
                idempotency_cache.set(scoped_key, 200, result)
            return result
        finally:
            release_agent_slug(unique_slug)
    finally:
        # No-op when set() already fired; unblocks waiters on unexpected exceptions.
        if scoped_key and idempotency_cache is not None:
            idempotency_cache.release(scoped_key)


@router.put("/api/agents/{name}")
async def update_agent(request: Request, name: str, body: AgentUpdate, user: CurrentUser = Depends(current_user)):
    """Update an existing agent's configuration."""
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    if body.host is not None:
        agent["host"] = body.host
    if body.qmd_index is not None:
        agent["qmd_index"] = body.qmd_index
    if body.color is not None:
        agent["color"] = body.color
    if body.emoji is not None:
        emoji = body.emoji.strip()
        agent["emoji"] = emoji if emoji else None
    if body.can_read_user_memory is not None:
        agent["can_read_user_memory"] = body.can_read_user_memory
    await save_config_locked(config, config.config_path)
    return {"status": "updated", "name": name}


class AgentPermissions(BaseModel):
    can_read_user_memory: bool | None = None


@router.put("/api/agents/{name}/permissions")
async def update_agent_permissions(request: Request, name: str, body: AgentPermissions, user: CurrentUser = Depends(current_user)):
    """Update an agent's permissions (e.g. user memory access)."""
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    if body.can_read_user_memory is not None:
        agent["can_read_user_memory"] = body.can_read_user_memory
    await save_config_locked(config, config.config_path)
    return {
        "status": "updated",
        "name": name,
        "permissions": {
            "can_read_user_memory": agent.get("can_read_user_memory", False),
        },
    }


async def _memory_read_target(request: Request, user: CurrentUser, name: str):
    """The (agent record, shelf) a person may opt in to reading.

    Only the agent's OWNER may do this, not any admin: the grant lets that
    person's own token read the agent's shelf, so it is theirs to give or
    withdraw about their own agent.
    """
    # An agent's own credential (its bound local token or a registry token)
    # acts for its owner elsewhere; here it must never, or an agent could open
    # its own memory to read.
    if getattr(request.state, "via", None) == "agent_token" or getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=403, detail="forbidden")
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        raise HTTPException(status_code=404, detail=f"Agent '{name}' not found")
    owner = await resolve_agent_owner(request, agent.get("name") or name)
    if owner is None or not user.user_id or owner != user.user_id:
        raise HTTPException(status_code=403, detail="forbidden")
    return agent


@router.put("/api/agents/{name}/memory-read")
async def opt_in_memory_read(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """The owner explicitly lets THEMSELVES read this agent's memory shelf
    (a ``memory:read`` grant: read only, person tokens only)."""
    await require_agent_owner_or_admin(request, user, name)
    agent = await _memory_read_target(request, user, name)
    from tinyagentos.shelf_grants import grant_person_read

    try:
        await grant_person_read(_get_grants_store(request), user.user_id, agent["name"])
    except ValueError:
        raise HTTPException(status_code=400, detail="agent has no valid memory shelf name")
    return {"agent": agent["name"], "shelf": agent["name"], "memory_read": True}


@router.delete("/api/agents/{name}/memory-read")
async def opt_out_memory_read(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Withdraw the owner's ``memory:read`` grant on this agent's shelf."""
    await require_agent_owner_or_admin(request, user, name)
    agent = await _memory_read_target(request, user, name)
    from tinyagentos.shelf_grants import revoke_person_read

    await revoke_person_read(_get_grants_store(request), user.user_id, agent["name"])
    return {"agent": agent["name"], "shelf": agent["name"], "memory_read": False}


@router.delete("/api/agents/{name}")
async def delete_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Archive an agent instead of hard-deleting it. The agent's
    container, workspace, and memory are preserved under an archive
    bucket so the user can restore it later — or permanently purge it
    via ``DELETE /api/agents/archived/{id}``.
    """
    await require_agent_owner_or_admin(request, user, name)
    result = await agent_archive.archive_agent_fully(request, name)
    if "error" in result:
        return JSONResponse({"error": result["error"]}, status_code=result["status_code"])
    return result


_VALID_MEMORY_PLUGINS = {"taosmd", "none"}
_VALID_MEMORY_MODES = {"both", "framework", "taosmd"}


def _memory_selection_error(memory_plugin: str | None, memory_mode: str | None) -> str | None:
    """Return an error message if the plugin/mode pair is invalid, else None.

    Shared by deploy and PATCH so the same request cannot be accepted on one
    route and rejected on the other. Each value is checked against its own set,
    and then the PAIR is checked: the two taOSmd-backed modes are incoherent
    when the taOSmd plugin is switched off, and validating the fields
    independently lets that combination through.

    "Switched off" means None *or* the string "none". The deploy wizard's
    "Skip memory for this agent" sends JSON null, not "none" (its state is
    typed ``"taosmd" | null``), so a pair check that only matched the string
    guarded a value the real caller never sends and let the one it does send
    through. Nothing downstream repairs a stored None either: ``setdefault``
    only fills a MISSING key and ``.get(k, default)`` returns the stored None,
    so prompt_assembly's ``== "taosmd"`` gate is False and the agent runs in a
    taOSmd-backed mode with no taOSmd rules in its prompt.

    On PATCH ``memory_plugin`` is typed ``str`` (non-nullable), so None here
    is always an explicit "skipped", never an omitted field.
    """
    if memory_plugin is not None and memory_plugin not in _VALID_MEMORY_PLUGINS:
        return (
            f"Invalid memory_plugin '{memory_plugin}'. "
            f"Must be one of: {sorted(_VALID_MEMORY_PLUGINS)}"
        )
    if memory_mode is not None and memory_mode not in _VALID_MEMORY_MODES:
        return (
            f"Invalid memory_mode '{memory_mode}'. "
            f"Must be one of: {sorted(_VALID_MEMORY_MODES)}"
        )
    if memory_plugin in (None, "none") and memory_mode in ("both", "taosmd"):
        chosen = "skipped" if memory_plugin is None else "'none'"
        return (
            f"memory_mode '{memory_mode}' needs the taOSmd memory plugin, but "
            f"the memory layer is {chosen}. Use memory_mode 'framework', or "
            "set memory_plugin to 'taosmd'."
        )
    return None


def _read_taosmd_default(data_dir):
    import json
    if data_dir is None:
        return None
    p = data_dir / "taosmd_default.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


class DeployAgentRequest(BaseModel):
    name: str
    framework: str = "none"
    model: str | None = None
    color: str = "#888888"
    # Optional unicode emoji shown next to the agent in the UI.  Stored on
    # the agent record; the frontend falls back to a framework-specific
    # default when unset.
    emoji: str | None = None
    memory_limit: str | None = None
    cpu_limit: int | None = None
    can_read_user_memory: bool = False
    # Optional pin: user explicitly picked a specific worker to run on.
    # None means "controller decides" (and for worker-hosted models the
    # controller will route to wherever the model already lives).
    target_worker: str | None = None
    # Worker failure policy fields (added in worker-failure-handling).
    on_worker_failure: str = "pause"
    fallback_models: list[str] = []
    # Persona fields (v2 persona system).
    soul_md: str = ""
    agent_md: str = ""
    memory_plugin: str | None = "taosmd"
    # Per-agent override for taOSmd device + tier. None -> use global default
    # from data_dir/taosmd_default.json set by the memory wizard.
    memory_config: dict | None = None
    # Memory mode: "both" (default), "framework" (native only), "taosmd" (taOSmd only).
    # Persisted on the agent record and injected as TAOS_MEMORY_MODE env var at
    # deploy time so the framework runtime can honour it without a separate push.
    memory_mode: str = "both"
    source_persona_id: str | None = None
    save_to_library: dict | None = None  # {"name": str, "description": str|None}
    # KV-cache quantisation — sent by DeployWizard; defaults mirror normalize_agent.
    kv_cache_quant_k: str = "fp16"
    kv_cache_quant_v: str = "fp16"
    kv_cache_quant_boundary_layers: int = 0


@router.post("/api/agents/deploy", dependencies=[Depends(require_admin)])
async def deploy_agent_endpoint(request: Request, body: DeployAgentRequest):
    """Deploy a new agent.

    Resolution order for the requested model (task #176 route-only stub):

    1. Controller-local model — runs on the controller like today.
    2. Cloud provider model (openai / anthropic / litellm) — unchanged,
       LiteLLM proxy handles it on the controller.
    3. Worker-hosted model, no ``target_worker`` pin — route to the
       worker that holds the model and return 202. The actual remote
       launch is deferred to Phase 1.5; for now we return the holder's
       name so the caller (and the user) knows where the agent needs
       to land.
    4. Worker-hosted model, ``target_worker`` pinned AND that worker has
       the model — runs on the pinned worker (also 202 stub today).
    5. Worker-hosted model, ``target_worker`` pinned but that worker
       does NOT have the model — 409 with the list of workers that do.
       We never silently retarget a pinned deploy.
    6. Model not found anywhere in the cluster — 404.
    """
    # Reject a non-chat model (e.g. embedding) before any side effects (#1740).
    rejection = _reject_non_chat_model((body.model or "").strip())
    if rejection is not None:
        return rejection

    # A caller that skips the memory layer without naming a mode gets the only
    # coherent mode, rather than a 400 for a contradiction it never stated.
    # memory_mode postdates memory_plugin, so a client that predates it sends
    # `memory_plugin: null` alone and would otherwise be rejected by the pair
    # check below against the "both" default it never chose. This is a
    # DERIVATION, not a guess: with no taOSmd plugin, "framework" is the only
    # mode left. An EXPLICIT contradiction is still an error, which is what the
    # deploy wizard sends (it always names memory_mode).
    if "memory_mode" not in body.model_fields_set and body.memory_plugin in (None, "none"):
        body.memory_mode = "framework"

    # Reject an invalid memory selection before any side effects, for the same
    # reason. memory_mode is persisted on the agent record AND injected as the
    # TAOS_MEMORY_MODE env var, so an unchecked value reaches the runtime as a
    # mode no branch handles, with nothing failing at the boundary.
    memory_error = _memory_selection_error(body.memory_plugin, body.memory_mode)
    if memory_error is not None:
        return JSONResponse({"error": memory_error}, status_code=400)

    # --- Idempotency guard ---
    idempotency_cache = getattr(request.app.state, "idempotency_cache", None)
    idempotency_key = request.headers.get("Idempotency-Key")
    # Scope the cache key by endpoint so /api/agents and /api/agents/deploy
    # cannot collide even when the client reuses the same header value.
    scoped_key = (
        f"{request.method}:{request.url.path}:{idempotency_key}"
        if idempotency_key
        else None
    )
    if scoped_key and idempotency_cache is not None:
        mode, event = idempotency_cache.try_reserve(scoped_key)
        if mode == "wait":
            await event.wait()
            cached = idempotency_cache.get(scoped_key)
            if cached is None:
                return JSONResponse({"error": "concurrent request failed"}, status_code=503)
            status, body = cached
            return JSONResponse(body, status_code=status)

    # Wrap so any unexpected exception still unblocks idempotency waiters.
    try:
        config = request.app.state.config
        display_name = body.name.strip()
        name_error = validate_agent_name(display_name)
        if name_error:
            if scoped_key and idempotency_cache is not None:
                idempotency_cache.set(scoped_key, 400, {"error": name_error})
            return JSONResponse({"error": name_error}, status_code=400)

        # Reserve a unique slug for this create path.
        try:
            unique_slug = await reserve_agent_slug(config, display_name)
        except ValueError as e:
            err = {"error": str(e)}
            if scoped_key and idempotency_cache is not None:
                idempotency_cache.set(scoped_key, 400, err)
            return JSONResponse(err, status_code=400)

        try:
            # Rewrite body.name to the unique slug; the original user-entered name
            # is preserved as display_name for the UI.
            body.name = unique_slug
            # Validate framework against catalog and check RAM headroom.
            fw_err = agent_deploy.validate_framework_and_ram(request, body)
            if fw_err is not None:
                if scoped_key and idempotency_cache is not None:
                    idempotency_cache.set(scoped_key, fw_err.status_code, json.loads(fw_err.body))
                return fw_err

            # ------------------------------------------------------------------
            # Cross-worker deploy routing (task #176 stub)
            # ------------------------------------------------------------------
            routed = agent_deploy.resolve_deploy_routing(request, body)
            if routed is not None:
                if scoped_key and idempotency_cache is not None:
                    idempotency_cache.set(scoped_key, routed.status_code, json.loads(routed.body))
                return routed

            # Explicit target_worker pin: create the agent container ON that
            # worker's nested incus (remote deploy) rather than locally. Resolves
            # the controller callback host (Tailscale IP) and prefetches the base.
            deploy_remote, deploy_taos_host, remote_err = await agent_deploy.configure_remote_deploy(request, body)
            if remote_err is not None:
                if scoped_key and idempotency_cache is not None:
                    idempotency_cache.set(scoped_key, remote_err.status_code, json.loads(remote_err.body))
                return remote_err

            data_dir = request.app.state.data_dir

            # Self-heal deferred taOSmd model downloads.
            # If the user deferred model pulls during setup and now deploys an
            # agent with taOSmd memory (memory_config None or matching the
            # deferred default), start the pull before the agent is marked ready.
            # If we cannot start the pull (no registry / offline) return 409
            # so the caller knows the agent cannot have memory search until the
            # downloads complete.
            self_heal_setup_task_id = None
            if body.memory_plugin == "taosmd" and body.memory_mode != "framework":
                default_data = _read_taosmd_default(data_dir)
                if default_data and default_data.get("models_skipped"):
                    agent_cfg = body.memory_config or {}
                    if not body.memory_config or (
                        agent_cfg.get("device_id") == default_data.get("device_id")
                        and agent_cfg.get("tier_id") == default_data.get("tier_id")
                    ):
                        registry = getattr(request.app.state, "registry", None)
                        if registry is None:
                            err_body = {
                                "error": (
                                    "Cannot deploy with taOSmd memory: deferred model downloads "
                                    "require the model registry. Complete memory setup first."
                                )
                            }
                            if scoped_key and idempotency_cache is not None:
                                idempotency_cache.set(scoped_key, 409, err_body)
                            return JSONResponse(err_body, status_code=409)

                        tier_id = default_data.get("tier_id", "standard")
                        from tinyagentos.routes.taosmd import MEMORY_TIERS, _run_setup, _tasks
                        tier_cfg = MEMORY_TIERS.get(tier_id)
                        if tier_cfg is not None:
                            tasks = _tasks(request)
                            existing_task_id = getattr(request.app.state, "taosmd_selfheal_task_id", None)
                            reuse = False
                            if existing_task_id is not None:
                                existing_task = tasks.get(existing_task_id)
                                if existing_task is not None and existing_task.get("state") not in {"done", "failed"}:
                                    task_id = existing_task_id
                                    self_heal_setup_task_id = task_id
                                    reuse = True

                            if not reuse:
                                request.app.state.taosmd_selfheal_task_id = None
                                task_id = str(uuid.uuid4())
                                tasks[task_id] = {
                                    "state": "pending",
                                    "progress_pct": 0,
                                    "message": "Queued…",
                                    "error": None,
                                }
                                asyncio.create_task(
                                    _run_setup(
                                        tasks,
                                        task_id,
                                        default_data.get("device_id", "local"),
                                        tier_id,
                                        tier_cfg,
                                        registry=registry,
                                        hardware_profile=getattr(request.app.state, "hardware_profile", None),
                                        backends=list(getattr(config, "backends", []) or []) if config else [],
                                        skip_models=False,
                                        data_dir=data_dir,
                                    )
                                )
                                request.app.state.taosmd_selfheal_task_id = task_id
                                self_heal_setup_task_id = task_id

            # Register the agent with taOSmd BEFORE mutating config so a failure
            # here aborts cleanly with no half-state. Skipped for memory_mode='framework'
            # because that mode explicitly opts out of taOSmd.
            if body.memory_mode != "framework":
                try:
                    request.app.state.taosmd_agent_registry.register_agent(unique_slug)
                except tm_agents.AgentExistsError:
                    pass  # idempotent — agent already registered, proceed normally
                except Exception as e:
                    logger.exception("register_agent(%s) failed", unique_slug)
                    err_body = {"error": f"Could not register agent with taosmd: {e}"}
                    if scoped_key and idempotency_cache is not None:
                        idempotency_cache.set(scoped_key, 500, err_body)
                    return JSONResponse(err_body, status_code=500)

            # Register the agent in the agent registry, minting a canonical_id.
            # Every deploy creates a NEW agent entry (slugs are made unique above),
            # so every deploy mints a fresh identity. Never reuse another config
            # entry's canonical_id by display_name: display names are not unique,
            # and two agents sharing a canonical identity would cross-wire token
            # subjects and memory namespaces.
            ar = getattr(request.app.state, "agent_registry", None)
            canonical_id = None
            agent_jwt = ""
            grants_store_for_deploy = None
            if ar is not None and getattr(ar, "_db", None) is not None:
                try:
                    user_id = getattr(request.state, "user_id", None) or ""
                    rec = await ar.register(
                        framework=body.framework,
                        display_name=display_name,
                        user_id=user_id,
                    )
                    canonical_id = rec.get("canonical_id")
                    # Add memory_read grant for the deployed agent.
                    try:
                        grants_store_for_deploy = _get_grants_store(request)
                        await grants_store_for_deploy.add_grant(canonical_id, "memory_read")
                        # The agent's own taOSmd shelf: the name it is registered
                        # with the memory service under, not its canonical_id.
                        if body.memory_mode != "framework":
                            await grants_store_for_deploy.add_shelf_grant(
                                canonical_id, "memory:shelf", unique_slug
                            )
                        grant_succeeded = True
                    except Exception as e:
                        logger.warning("Failed to add memory_read grant for %s: %s", canonical_id, e)
                        grant_succeeded = False
                    if grant_succeeded and canonical_id is not None:
                        # Mint registry JWT for the deployed agent.
                        try:
                            private_pem, _public_pem = _get_keypair(request)
                            agent_jwt = mint_registry_token(
                                canonical_id,
                                private_pem,
                                user_id=user_id,
                                framework=body.framework,
                            )
                        except Exception as e:
                            logger.warning("Failed to mint registry token for %s: %s", canonical_id, e)
                            agent_jwt = ""
                    else:
                        agent_jwt = ""
                except ValueError as e:
                    # Reserved-prefix names are a user error, not a server fault.
                    err_body = {"error": str(e)}
                    if scoped_key and idempotency_cache is not None:
                        idempotency_cache.set(scoped_key, 400, err_body)
                    return JSONResponse(err_body, status_code=400)
                except Exception as e:
                    logger.exception("agent_registry.register(%s) failed", unique_slug)
                    err_body = {"error": f"Could not register agent in registry: {e}"}
                    if scoped_key and idempotency_cache is not None:
                        idempotency_cache.set(scoped_key, 500, err_body)
                    return JSONResponse(err_body, status_code=500)

            # Add agent entry immediately with deploying status. qmd_url has
            # been removed from the agent schema — every agent reads and writes
            # through the shared host qmd.service, addressed by agent name and
            # the bind-mounted per-agent SQLite at /memory. See
            # docs/design/framework-agnostic-runtime.md.
            from tinyagentos.config import normalize_agent
            emoji = (body.emoji or "").strip() or None
            new_agent = normalize_agent({
                "name": body.name,
                "display_name": display_name,
                "host": "",
                "color": body.color,
                "emoji": emoji,
                "status": "deploying",
                "can_read_user_memory": body.can_read_user_memory,
                "on_worker_failure": body.on_worker_failure,
                "fallback_models": [m for m in body.fallback_models if m],
                "model": body.model,
                "framework": body.framework,
            })
            # Apply persona fields to the agent record.
            new_agent["soul_md"] = body.soul_md
            new_agent["agent_md"] = body.agent_md
            new_agent["memory_plugin"] = body.memory_plugin
            new_agent["memory_config"] = body.memory_config
            new_agent["memory_mode"] = body.memory_mode
            new_agent["source_persona_id"] = body.source_persona_id
            new_agent["migrated_to_v2_personas"] = True
            new_agent["registry_canonical_id"] = canonical_id
            # Apply KV-cache quantisation choices from the deploy wizard.
            new_agent["kv_cache_quant_k"] = body.kv_cache_quant_k
            new_agent["kv_cache_quant_v"] = body.kv_cache_quant_v
            new_agent["kv_cache_quant_boundary_layers"] = body.kv_cache_quant_boundary_layers

            config.agents.append(new_agent)
            await save_config_locked(config, config.config_path)
        finally:
            # Release the reserved slug once the entry is appended (or the
            # create path failed before config mutation) so a later
            # archive/restore or redeploy of the same name can reuse it.
            release_agent_slug(unique_slug)

        # Write to user persona library if requested.
        if body.save_to_library:
            store = getattr(request.app.state, "user_personas", None)
            if store is not None:
                store.create(
                    name=body.save_to_library.get("name") or body.name,
                    description=body.save_to_library.get("description"),
                    soul_md=body.soul_md,
                    agent_md=body.agent_md,
                )

        # Record deploy task
        deploy_tasks = request.app.state.deploy_tasks
        deploy_tasks[body.name] = {"status": "deploying", "name": body.name}

        from tinyagentos.deployer import DeployRequest, deploy_agent
        llm_proxy = getattr(request.app.state, "llm_proxy", None)
        secrets_store = getattr(request.app.state, "secrets", None)
        grants_store_for_revoke = grants_store_for_deploy
        if grants_store_for_revoke is None:
            try:
                grants_store_for_revoke = _get_grants_store(request)
            except Exception:
                grants_store_for_revoke = None

        async def _background_deploy():
            try:
                # Wait for deferred model pull if one was started.
                if self_heal_setup_task_id is not None:
                    setup_tasks = getattr(request.app.state, "taosmd_setup_tasks", {})
                    setup_task = setup_tasks.get(self_heal_setup_task_id)
                    if setup_task is not None:
                        terminal = {"done", "failed"}
                        if setup_task.get("state") not in terminal:
                            last_progress = setup_task.get("progress_pct")
                            last_message = setup_task.get("message")
                            stall_seconds = 0
                            max_stall_seconds = 600
                            while True:
                                await asyncio.sleep(1)
                                setup_task = setup_tasks.get(self_heal_setup_task_id)
                                if setup_task is None or setup_task.get("state") in terminal:
                                    break
                                pct = setup_task.get("progress_pct")
                                msg = setup_task.get("message")
                                if pct == last_progress and msg == last_message:
                                    stall_seconds += 1
                                    if stall_seconds >= max_stall_seconds:
                                        setup_task = {
                                            "state": "failed",
                                            "message": "model download stalled — no progress for 10 minutes",
                                        }
                                        break
                                else:
                                    stall_seconds = 0
                                    last_progress = pct
                                    last_message = msg

                        real_entry = setup_tasks.get(self_heal_setup_task_id)
                        if real_entry is not None and real_entry.get("state") in terminal:
                            request.app.state.taosmd_selfheal_task_id = None

                        if setup_task.get("state") != "done":
                            agent = find_agent(config, body.name)
                            if agent is not None:
                                agent["status"] = "failed"
                            err_msg = (setup_task or {}).get("error") or (setup_task or {}).get("message") or "Setup failed"
                            deploy_tasks[body.name] = {
                                "status": "failed",
                                "name": body.name,
                                "error": err_msg,
                            }
                            if canonical_id is not None and grants_store_for_revoke is not None:
                                try:
                                    await grants_store_for_revoke.revoke_grant(canonical_id, "memory_read")
                                except Exception as revoke_exc:
                                    logger.warning("Failed to revoke memory_read grant for %s: %s", canonical_id, revoke_exc)
                            notif = getattr(request.app.state, "notifications", None)
                            if notif:
                                await notif.add(
                                    title=f"Deploy failed: {body.name}",
                                    message=f"Deploy failed for {body.name}: {err_msg}",
                                    level="error",
                                    source="agents.deploy",
                                )
                            await save_config_locked(config, config.config_path)
                            return

                        # Setup succeeded: clear models_skipped so future deploys
                        # don't re-trigger the pull.
                        current_default = _read_taosmd_default(data_dir)
                        if current_default and current_default.get("models_skipped"):
                            current_default["models_skipped"] = False
                            import json
                            p = data_dir / "taosmd_default.json"
                            p.write_text(json.dumps(current_default))

                # Prefetch the base onto the worker here (not in the request
                # path) so a cold ~300-500MB import never blocks POST /deploy.
                if deploy_remote:
                    await agent_deploy.prefetch_base_onto_worker(request, body)
                result = await deploy_agent(DeployRequest(
                    name=body.name,
                    framework=body.framework,
                    model=body.model,
                    data_dir=data_dir,
                    color=body.color,
                    emoji=emoji,
                    memory_limit=body.memory_limit,
                    cpu_limit=body.cpu_limit,
                    extra_config={
                        "llm_proxy": llm_proxy,
                        "registry": request.app.state.registry,
                        "llm_gateway_port": llm_gateway_live_port(request.app.state),
                        "agent_controller_port": agent_controller_live_port(request.app.state),
                        "llm_gateway_models_problem": llm_gateway_models_check(request.app.state),
                    },
                    can_read_user_memory=body.can_read_user_memory,
                    secrets_store=secrets_store,
                    remote=deploy_remote,
                    taos_host=deploy_taos_host,
                    memory_mode=body.memory_mode,
                    agent_token=agent_jwt,
                    registry_canonical_id=canonical_id,
                ))
                agent = find_agent(config, body.name)
                if result.get("success"):
                    if agent is not None:
                        agent["host"] = result.get("ip", "")
                        if deploy_remote:
                            agent["remote"] = deploy_remote
                            agent["placement_source"] = "user"
                        agent["status"] = "running"
                        agent["llm_key"] = result.get("llm_key")
                        # Pin the Incus project the container was created in so
                        # GET /api/agents/containers can disambiguate a
                        # taos-agent-<name> that lives in two projects. Only set
                        # it when the deployer resolved one and the record does
                        # not already carry a pin (a re-deploy must not clobber a
                        # pin the operator moved the container to by hand).
                        if not agent.get("incus_project"):
                            agent_incus_project = result.get("incus_project")
                            if agent_incus_project:
                                agent["incus_project"] = agent_incus_project
                        # Save config now so the bootstrap endpoint can return
                        # the llm_key before we start the openclaw service.
                        await save_config_locked(config, config.config_path)
                        # Start the openclaw service now that llm_key is written.
                        # install.sh enables the service but defers start so the
                        # bootstrap endpoint (which requires llm_key) succeeds.
                        if body.framework == "openclaw":
                            try:
                                from tinyagentos.containers import exec_in_container
                                container_name = agent_container_target(agent)
                                start_code, start_out = await exec_in_container(
                                    container_name,
                                    ["systemctl", "start", "openclaw.service"],
                                    timeout=30,
                                )
                                if start_code != 0:
                                    logger.warning(
                                        "openclaw service start returned %d: %s",
                                        start_code, start_out
                                    )
                                else:
                                    logger.info("openclaw.service started in %s", container_name)
                            except Exception as exc:  # noqa: BLE001
                                logger.warning("Failed to start openclaw.service: %s", exc)
                        # Auto-create a 1:1 DM channel so the Messages app
                        # shows this agent immediately. Safe to call even if
                        # the channel exists from a prior failed deploy — the
                        # store doesn't enforce uniqueness on name, so at worst
                        # you get duplicate entries. In practice this branch
                        # only runs on first successful deploy for a given
                        # agent record because the route creates the agent
                        # with status='deploying'.
                        if not agent.get("chat_channel_id"):
                            await agent_import._ensure_dm_channel(request, body.name, agent)
                    deploy_tasks[body.name] = {"status": "success", "name": body.name, "result": result}
                else:
                    if agent is not None:
                        agent["status"] = "failed"
                    err_msg = result.get("error", "unknown error")
                    deploy_tasks[body.name] = {
                        "status": "failed",
                        "name": body.name,
                        "error": err_msg,
                    }
                    if canonical_id is not None and grants_store_for_revoke is not None:
                        try:
                            await grants_store_for_revoke.revoke_grant(canonical_id, "memory_read")
                        except Exception as revoke_exc:
                            logger.warning("Failed to revoke memory_read grant for %s: %s", canonical_id, revoke_exc)
                    notif = getattr(request.app.state, "notifications", None)
                    if notif:
                        await notif.add(
                            title=f"Deploy failed: {body.name}",
                            message=f"Deploy failed for {body.name}: {err_msg}",
                            level="error",
                            source="agents.deploy",
                        )
            except Exception as exc:  # noqa: BLE001
                agent = find_agent(config, body.name)
                if agent is not None:
                    agent["status"] = "failed"
                err_msg = str(exc)
                deploy_tasks[body.name] = {
                    "status": "failed",
                    "name": body.name,
                    "error": err_msg,
                }
                if canonical_id is not None and grants_store_for_revoke is not None:
                    try:
                        await grants_store_for_revoke.revoke_grant(canonical_id, "memory_read")
                    except Exception as revoke_exc:
                        logger.warning("Failed to revoke memory_read grant for %s: %s", canonical_id, revoke_exc)
                notif = getattr(request.app.state, "notifications", None)
                if notif:
                    await notif.add(
                        title=f"Deploy failed: {body.name}",
                        message=f"Deploy failed for {body.name}: {err_msg}",
                        level="error",
                        source="agents.deploy",
                    )
            finally:
                await save_config_locked(config, config.config_path)

        cm = getattr(request.app.state, "cluster_manager", None)
        if cm is not None:
            cm._spawn_background_task(_background_deploy())
        else:
            asyncio.create_task(_background_deploy())

        # Archive smoke-check: verify trace path end-to-end after provisioning.
        # A failure here does NOT abort the deploy — it surfaces a warning flag.
        smoke_ok = await agent_deploy.archive_smoke_check(request, unique_slug, body.framework)

        result = {"status": "deploying", "name": body.name, "archive_smoke_ok": smoke_ok}

        if scoped_key and idempotency_cache is not None:
            idempotency_cache.set(scoped_key, 200, result)

        return result
    finally:
        # No-op when set() already fired; unblocks waiters on unexpected exceptions.
        if scoped_key and idempotency_cache is not None:
            idempotency_cache.release(scoped_key)


async def _bulk_container_op(config, op):
    """Run an async container op over every configured agent, collecting per-agent results.

    `op` is an async callable taking the container target (e.g. start_container).
    Returns {agent_name: {"success": bool}} or {"success": False, "error": str} on exception.
    """
    results = {}
    for agent in config.agents:
        name = agent["name"]
        try:
            result = await op(agent_container_target(agent))
            results[name] = {"success": result.get("success", False)}
        except Exception as e:
            results[name] = {"success": False, "error": str(e)}
    return results


@router.post("/api/agents/bulk/start", dependencies=[Depends(require_admin)])
async def bulk_start_agents(request: Request):
    """Start all agent containers."""
    from tinyagentos.containers import start_container
    config = request.app.state.config
    results = await _bulk_container_op(config, start_container)
    return {"action": "start", "results": results}


@router.post("/api/agents/bulk/stop", dependencies=[Depends(require_admin)])
async def bulk_stop_agents(request: Request):
    """Stop all agent containers with graceful prepare, then force-kill after 2s grace.

    SIGTERM is sent first via incus stop. After a 2-second grace window,
    any containers still running are force-killed with SIGKILL (incus stop --force).
    In-flight agent framework work is cancelled by the prepare step;
    LLM calls and tool invocations are terminated when the container dies.
    """
    from tinyagentos.containers import list_containers, stop_container
    from tinyagentos.routes.agent_listing import list_agent_containers_all

    config = request.app.state.config
    orchestrator = getattr(request.app.state, "orchestrator", None)
    report = {}
    if orchestrator is not None:
        report = await orchestrator.prepare("all", "stop")

    # Phase 1: Grace window + force-kill (started first to overlap with graceful stop)
    # (shielded from cancellation; no route-level timeout applies)
    async def _grace_kill():
        await asyncio.sleep(2)
        try:
            listing = await list_agent_containers_all(config, local=list_containers)
        except Exception:
            logger.warning(
                "agent listing raised; incus may be unhealthy. Skipping force-kill."
            )
            return {}
        if not listing.rows and config.agents:
            logger.warning(
                "agent listing returned empty; incus may be unhealthy. "
                "Attempting force-kill on all configured agents."
            )
        running = {
            agent_container_target(a)
            for a in config.agents
            for c in listing.rows
            if c.agent_name == a.get("name") and c.machine == (a.get("remote") or "local")
            and c.status in ("Running", "Stopping")
        }
        incus_unhealthy = not listing.rows and bool(config.agents)

        async def _force_kill_one(agent):
            name = agent["name"]
            container_target = agent_container_target(agent)
            try:
                if container_target in running or incus_unhealthy:
                    force_result = await stop_container(container_target, force=True)
                    return name, {
                        "force_killed": force_result.get("success", False),
                        "output": force_result.get("output", ""),
                    }
            except Exception as e:
                return name, {"force_killed": False, "error": str(e)}
            return name, None

        gathered = await asyncio.gather(
            *[_force_kill_one(agent) for agent in config.agents],
            return_exceptions=True,
        )
        force_results = {}
        for item in gathered:
            if isinstance(item, BaseException):
                logger.warning("Force-kill task failed: %s", item)
                continue
            name, data = item
            if data:
                force_results[name] = data
                if not data.get("force_killed", True):
                    logger.warning("Force-kill of %s failed", name)
        return force_results

    grace_task = asyncio.create_task(_grace_kill())

    # Phase 2: SIGTERM every agent container
    try:
        results = await _bulk_container_op(config, stop_container)
    except BaseException:
        grace_task.cancel()
        try:
            await grace_task
        except asyncio.CancelledError:
            pass
        raise

    try:
        force_results = await asyncio.shield(grace_task)
    except asyncio.CancelledError:
        await grace_task
        raise

    return {
        "action": "stop",
        "prepare_report": report,
        "results": results,
        "force_kill_results": force_results,
    }


@router.post("/api/agents/bulk/restart", dependencies=[Depends(require_admin)])
async def bulk_restart_agents(request: Request):
    """Restart all agent containers."""
    from tinyagentos.containers import restart_container
    config = request.app.state.config
    results = await _bulk_container_op(config, restart_container)
    return {"action": "restart", "results": results}


@router.post("/api/agents/{name}/start")
async def start_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Start an agent's LXC container.

    A stop goes through the graceful-shutdown prepare, which marks the agent
    paused; a successful start clears that flag so the agent is not left
    reading as paused while its container runs.
    """
    await require_agent_owner_or_admin(request, user, name)
    from tinyagentos.containers import start_container

    config = request.app.state.config
    agent = find_agent(config, name)
    if agent is None:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    result = await start_container(agent_container_target(agent))
    if not result.get("success"):
        return JSONResponse(
            {"error": f"Could not start agent '{name}': {result.get('output', '').strip()}"},
            status_code=500,
        )
    if agent.get("paused"):
        agent["paused"] = False
        await save_config_locked(config, config.config_path)
    return result


@router.post("/api/agents/{name}/pause")
async def pause_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Pause an agent: best-effort graceful prepare, then freeze its container.

    The container is frozen with ``incus pause`` (in its own project) so the
    agent really stops running, and the agent is marked ``paused=True``.
    Resume unfreezes it.
    """
    await require_agent_owner_or_admin(request, user, name)
    from tinyagentos.containers import get_container_state, pause_container

    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    container_target = agent_container_target(agent)
    state = await get_container_state(container_target)
    if state is None:
        return JSONResponse(
            {"error": f"No container found for agent '{name}'"}, status_code=404,
        )
    if state["status"] != "Running":
        return JSONResponse(
            {"error": f"Agent '{name}' is not running (container is {state['status']})"},
            status_code=409,
        )
    orchestrator = getattr(request.app.state, "orchestrator", None)
    report = {}
    if orchestrator is not None:
        try:
            report = await orchestrator.prepare([name], "pause")
        except Exception:  # noqa: BLE001 - prepare is best-effort; the freeze is the pause
            logger.warning("pause prepare failed for %s", name, exc_info=True)
    result = await pause_container(container_target)
    if not result.get("success"):
        # The container is still running, so the agent must not read as
        # paused. prepare() marks the agent paused before the freeze, so undo
        # that here too.
        agent["paused"] = False
        await save_config_locked(config, config.config_path)
        return JSONResponse(
            {
                "error": f"Could not freeze agent '{name}': {result.get('output', '').strip()}",
                "paused": False,
                "frozen": False,
            },
            status_code=500,
        )
    # Persist the flag only once the freeze succeeded (prepare() may already
    # have set it; set it here so it is recorded without an orchestrator too).
    agent["paused"] = True
    agent["paused_by_restart"] = False
    await save_config_locked(config, config.config_path)
    return {"status": "paused", "name": name, "paused": True, "frozen": True, "report": report}


@router.post("/api/agents/{name}/stop")
async def stop_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Gracefully prepare, then stop an agent's LXC container with force-kill after 2s.

    Sends SIGTERM via incus stop. After a 2-second grace window, if the container
    is still running, sends SIGKILL (incus stop --force) to guarantee termination.
    """
    await require_agent_owner_or_admin(request, user, name)
    from tinyagentos.containers import list_containers, stop_container
    from tinyagentos.routes.agent_listing import list_agent_containers_all

    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    orchestrator = getattr(request.app.state, "orchestrator", None)
    report = {}
    if orchestrator is not None:
        report = await orchestrator.prepare([name], "stop")

    container_target = agent_container_target(agent)

    # Grace window + force-kill (started first to overlap with graceful stop)
    # (shielded from cancellation; no route-level timeout applies)
    async def _grace_kill():
        await asyncio.sleep(2)
        try:
            listing = await list_agent_containers_all(config, local=list_containers)
        except Exception:
            logger.warning(
                "agent listing raised; incus may be unhealthy. Skipping force-kill."
            )
            return (False, "")
        row = next(
            (c for c in listing.rows if c.agent_name == name and c.machine == (agent.get("remote") or "local")),
            None,
        )
        if row is None:
            logger.warning("force-kill: no container row for agent '%s' on its own machine", name)
            return (False, "")
        if row.status in ("Running", "Stopping"):
            force_result = await stop_container(container_target, force=True)
            success = force_result.get("success", False)
            if not success:
                logger.warning(
                    "Force-kill of %s failed: %s",
                    container_target,
                    force_result.get("output", "unknown"),
                )
            return (success, force_result.get("output", ""))
        return (False, "")

    grace_task = asyncio.create_task(_grace_kill())

    try:
        stop_result = await stop_container(container_target)
    except BaseException:
        grace_task.cancel()
        try:
            await grace_task
        except asyncio.CancelledError:
            pass
        raise

    try:
        force_killed, force_output = await asyncio.shield(grace_task)
    except asyncio.CancelledError:
        await grace_task
        raise

    return {
        "prepare_report": report,
        "stop_result": stop_result,
        "force_killed": force_killed,
        "force_output": force_output,
    }


@router.post("/api/agents/{name}/restart")
async def restart_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Restart an agent's LXC container."""
    await require_agent_owner_or_admin(request, user, name)
    from tinyagentos.containers import restart_container
    config = request.app.state.config
    agent = find_agent(config, name)
    if agent is None:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    result = await restart_container(agent_container_target(agent))
    if not result.get("success"):
        return JSONResponse(
            {"error": f"Could not restart agent '{name}': {result.get('output', '').strip()}"},
            status_code=500,
        )
    return result


@router.get("/api/agents/{name}/logs", dependencies=[Depends(_require_agent_access)])
async def agent_logs(request: Request, name: str, lines: int = 100):
    """Get recent journal logs from an agent's container.

Logs come from the machine the agent record names, so a name that exists on
two machines logs only the one in the record.
"""
    from tinyagentos.containers import get_container_logs
    config = request.app.state.config
    agent = find_agent(config, name)
    if agent is None:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    logs = await get_container_logs(agent_container_target(agent), lines=lines)
    return {"name": name, "logs": logs}


@router.get("/api/agents/{name}/export", dependencies=[Depends(_require_agent_access)])
async def export_agent(request: Request, name: str):
    """Export an agent's full config as portable JSON."""
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)

    # Gather channel assignments
    channel_store = request.app.state.channels
    channels = await channel_store.list_for_agent(name)
    channel_export = [
        {"type": ch["type"], "config": ch.get("config", {})}
        for ch in channels
    ]

    # Gather group memberships
    relationship_mgr = request.app.state.relationships
    groups = await relationship_mgr.get_agent_groups(name)
    group_names = [g["name"] for g in groups]

    return {
        "version": EXPORT_VERSION,
        "agent": _public_agent(agent),
        "channels": channel_export,
        "groups": group_names,
    }


class AgentImportData(BaseModel):
    """Explicit field allowlist for the per-agent dict in a JSON import bundle.

    Only user-facing configuration fields survive import. Operational keys
    such as ``llm_key``, ``permitted_models``, ``registry_canonical_id`` and
    ``can_read_user_memory`` are stripped (``extra="ignore"``) so an exported
    or third-party bundle cannot silently inject secrets or grant privileges.
    """

    model_config = ConfigDict(extra="ignore")
    name: str
    host: str | None = None
    qmd_index: str | None = None
    color: str | None = None
    emoji: str | None = None
    display_name: str | None = None


class AgentImport(BaseModel):
    version: int = 1
    agent: AgentImportData
    channels: list[dict] = []
    groups: list[str] = []


@router.post("/api/agents/import", dependencies=[Depends(require_admin)])
async def import_agent(request: Request):
    """Import an agent.

    Two content types share this path:

    * ``multipart/form-data``: a Hermes profile EXPORT bundle upload
      (framework + bundle file + name + model + secrets JSON). Deploys a
      Hermes agent and restores the profile inside the container. Handled
      by ``agent_import.import_hermes_agent``.
    * ``application/json``: the existing portable JSON config import
      (``AgentImport`` body) used by the export/import round-trip.

    Dispatch on Content-Type so both clients keep working on one route.
    """
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data") or content_type.startswith(
        "application/x-www-form-urlencoded"
    ):
        form = await request.form()
        bundle = form.get("bundle")
        pause_jobs = form.get("pause_jobs", "false").lower() == "true"
        return await agent_import.import_hermes_agent(
            request,
            framework=str(form.get("framework", "")),
            bundle=bundle if hasattr(bundle, "filename") else None,
            name=str(form.get("name", "")),
            model=(str(form["model"]) if form.get("model") else None),
            secrets=(str(form["secrets"]) if form.get("secrets") else None),
            pause_jobs=pause_jobs,
            source_host=(str(form["source_host"]) if form.get("source_host") else None),
        )

    # JSON config import.
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "request body must be JSON or multipart/form-data"}, status_code=400)
    try:
        body = AgentImport(**payload)
    except Exception as e:
        return JSONResponse({"error": f"invalid import payload: {e}"}, status_code=400)
    return await _import_agent_json(request, body)


async def _import_agent_json(request: Request, body: AgentImport):
    """Import an agent from an exported JSON config.

    Reuses the create path's name validation and slugification so the
    imported agent lands under the same container-safe slug a fresh
    ``POST /api/agents`` would produce. The ``AgentImportData`` allowlist
    ensures privileged keys never reach ``config.yaml``.
    """
    config = request.app.state.config

    agent_in = body.agent
    name = agent_in.name.strip()
    if not name:
        return JSONResponse({"error": "Agent name is required in export data"}, status_code=400)
    name_error = validate_agent_name(name)
    if name_error:
        return JSONResponse({"error": name_error}, status_code=400)
    # JSON import never suffixes: it reuses the slugified name verbatim
    # and refuses to overwrite an existing or in-flight agent.
    slug = slugify_agent_name(name)
    if find_agent(config, slug) is not None:
        return JSONResponse({"error": f"Agent '{name}' already exists"}, status_code=409)
    async with _reserved_slugs_lock:
        if slug in _reserved_agent_slugs:
            return JSONResponse({"error": f"Agent '{name}' already exists"}, status_code=409)
        _reserved_agent_slugs.add(slug)
    try:
        # Build the persisted agent from the allowlisted model only, then
        # rewrite name/display_name exactly as the create route does.
        agent = agent_in.model_dump(exclude_unset=True)
        agent["name"] = slug
        agent["display_name"] = name
        config.agents.append(agent)
        await save_config_locked(config, config.config_path)

        # Restore channel assignments
        channel_store = request.app.state.channels
        for ch in body.channels:
            await channel_store.add(slug, ch.get("type", ""), ch.get("config", {}))

        # Restore group memberships
        relationship_mgr = request.app.state.relationships
        existing_groups = await relationship_mgr.list_groups()
        group_map = {g["name"]: g["id"] for g in existing_groups}
        for group_name in body.groups:
            if group_name in group_map:
                await relationship_mgr.add_member(group_map[group_name], slug)

        return {"status": "imported", "name": slug}
    finally:
        # Release the reserved slug once the entry is appended (or the
        # import path failed before config mutation).
        release_agent_slug(slug)


@router.delete("/api/agents/{name}/destroy")
async def destroy_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Kept for API compatibility. Same behaviour as DELETE
    /api/agents/{name} — archives the agent. True permanent deletion
    happens via ``DELETE /api/agents/archived/{id}``.
    """
    await require_agent_owner_or_admin(request, user, name)
    result = await agent_archive.archive_agent_fully(request, name)
    if "error" in result:
        return JSONResponse({"error": result["error"]}, status_code=result["status_code"])
    return result


@router.post("/api/agents/archived/{archive_id}/restore")
async def restore_archived_agent(request: Request, archive_id: str, user: CurrentUser = Depends(current_user)):
    """Restore an archived agent back to active status."""
    await require_agent_owner_or_admin(request, user, _archive_owner_id(request, archive_id), exact=True)
    return await agent_archive.restore_archived(request, archive_id)


@router.delete("/api/agents/archived/{archive_id}")
async def purge_archived_agent(request: Request, archive_id: str, user: CurrentUser = Depends(current_user)):
    """Permanently purge an archived agent."""
    await require_agent_owner_or_admin(request, user, _archive_owner_id(request, archive_id), exact=True)
    return await agent_archive.purge_archived(request, archive_id)


@router.post("/api/agents/reconcile-orphan-channels", dependencies=[Depends(require_admin)])
async def reconcile_orphan_channels(request: Request):
    """Archive agent DM channels whose agent is in no list (active, failed,
    or archived). Idempotent; never hard-deletes. Returns the channels
    archived on this pass."""
    from tinyagentos.chat.orphan_reconcile import reconcile_orphan_dm_channels

    config = request.app.state.config
    chat_channels = request.app.state.chat_channels
    registry_ids = await _registry_canonical_ids(request.app.state)
    archived = await reconcile_orphan_dm_channels(
        config, chat_channels, registry_ids=registry_ids
    )
    return {"status": "ok", "archived": archived, "count": len(archived)}


@router.post("/api/agents/reconcile-orphan-containers", dependencies=[Depends(require_admin)])
async def reconcile_orphan_containers(request: Request, clean: bool = False):
    """Find taOS containers with no backing agent record (live or archived).

    Report-only by default. Pass ``?clean=true`` to snapshot-then-archive each
    orphan so it gets a restore point and shows in Archived. Idempotent; only
    ever touches containers carrying the taOS naming prefix."""
    from tinyagentos.agent_orphan_reconcile import reconcile_orphaned_agent_containers

    results = await reconcile_orphaned_agent_containers(request, clean=clean)
    return {"status": "ok", "containers": results, "count": len(results)}


async def _registry_canonical_ids(state) -> list[str]:
    """Best-effort list of canonical agent ids from the registry, so the
    reconcile can recognise a former agent whose config row is gone."""
    registry = getattr(state, "agent_registry", None)
    if registry is None:
        return []
    try:
        rows = await registry.list_all()
    except Exception:  # noqa: BLE001
        return []
    return [r.get("canonical_id") for r in rows if r.get("canonical_id")]


@router.post("/api/agents/{name}/resume")
async def resume_agent(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Resume an agent: unfreeze its container if frozen, then clear the flag.

    A container that is already running (e.g. the flag was left set by a
    controller restart) only has its flag cleared.
    """
    await require_agent_owner_or_admin(request, user, name)
    from tinyagentos.containers import get_container_state, start_container

    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    container_target = agent_container_target(agent)
    state = await get_container_state(container_target)
    if state is not None and state["status"] == "Frozen":
        # ``incus start`` on a Frozen instance unfreezes it.
        result = await start_container(container_target)
        if not result.get("success"):
            return JSONResponse(
                {"error": f"Could not unfreeze agent '{name}': {result.get('output', '').strip()}"},
                status_code=500,
            )
    if not agent.get("paused", False):
        return {"status": "ok", "name": name, "paused": False}
    agent["paused"] = False
    await save_config_locked(config, config.config_path)
    return {"status": "resumed", "name": name, "paused": False}


class PersonaPatch(BaseModel):
    soul_md: str | None = None
    agent_md: str | None = None
    source_persona_id: str | None = None


@router.patch("/api/agents/{slug}/persona")
async def patch_agent_persona(request: Request, slug: str, body: PersonaPatch, user: CurrentUser = Depends(current_user)):
    """Partially update an agent's persona fields (soul_md, agent_md, source_persona_id)."""
    await require_agent_owner_or_admin(request, user, slug)
    config = request.app.state.config
    agent = find_agent(config, slug)
    if not agent:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    if body.soul_md is not None:
        agent["soul_md"] = body.soul_md
    if body.agent_md is not None:
        agent["agent_md"] = body.agent_md
    if body.source_persona_id is not None:
        agent["source_persona_id"] = body.source_persona_id
    await save_config_locked(config, config.config_path)
    return {"status": "ok", "agent": _public_agent(agent)}


class MemoryPatch(BaseModel):
    memory_plugin: str
    memory_mode: str | None = None


@router.patch("/api/agents/{slug}/memory")
async def patch_agent_memory(request: Request, slug: str, body: MemoryPatch, user: CurrentUser = Depends(current_user)):
    """Set the memory_plugin and/or memory_mode for an agent."""
    await require_agent_owner_or_admin(request, user, slug)
    memory_error = _memory_selection_error(body.memory_plugin, body.memory_mode)
    if memory_error is not None:
        return JSONResponse({"error": memory_error}, status_code=400)
    config = request.app.state.config
    agent = find_agent(config, slug)
    if not agent:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    agent["memory_plugin"] = body.memory_plugin
    if body.memory_mode is not None:
        agent["memory_mode"] = body.memory_mode
    await save_config_locked(config, config.config_path)
    return {"status": "ok", "agent": _public_agent(agent)}


@router.post("/api/agents/{slug}/dismiss-migration-banner")
async def dismiss_migration_banner(request: Request, slug: str, user: CurrentUser = Depends(current_user)):
    """Flip migrated_to_v2_personas to True, hiding the migration banner."""
    await require_agent_owner_or_admin(request, user, slug)
    config = request.app.state.config
    agent = find_agent(config, slug)
    if not agent:
        return JSONResponse({"error": f"Agent '{slug}' not found"}, status_code=404)
    agent["migrated_to_v2_personas"] = True
    await save_config_locked(config, config.config_path)
    return {"status": "ok"}


class AgentModelUpdate(BaseModel):
    model: str


@router.post("/api/agents/{name}/model")
async def update_agent_model(request: Request, name: str, body: AgentModelUpdate, user: CurrentUser = Depends(current_user)):
    """Update an agent's primary model and resume it if it was paused.

    Validates the requested model against currently-reachable cluster models
    (local backend catalog + online workers).  Returns 409 if the model is
    not reachable anywhere in the cluster right now.
    """
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)

    model_id = body.model.strip()
    if not model_id:
        return JSONResponse({"error": "model must not be empty"}, status_code=400)

    rejection = _reject_non_chat_model(model_id)
    if rejection is not None:
        return rejection

    # Validate reachability against the live cluster state.
    from tinyagentos.cluster.model_resolver import (
        describe_downloaded_backend_down,
        resolve_model_location,
    )

    location = resolve_model_location(request, model_id)

    if location.kind == "downloaded_backend_down":
        return JSONResponse(
            {
                "error": describe_downloaded_backend_down(location, model_id),
                "model": model_id,
                "backend": location.backend_id,
            },
            status_code=409,
        )

    if location.kind == "not_found":
        return JSONResponse(
            {
                "error": (
                    f"model '{model_id}' is not reachable anywhere in the cluster right now. "
                    f"Make sure the model is downloaded and the worker is online."
                ),
                "model": model_id,
            },
            status_code=409,
        )

    # Update the agent's model and clear the paused flag so it can
    # immediately start accepting calls on the new model.
    agent["model"] = model_id
    was_paused = agent.get("paused", False)
    agent["paused"] = False

    # Ensure the new primary is in the permitted set and scope the key to
    # the full permitted set (not just [model_id]).
    permitted = agent.get("permitted_models") or []
    if model_id not in permitted:
        permitted = [model_id, *permitted]
    agent["permitted_models"] = permitted

    await save_config_locked(config, config.config_path)

    # Re-scope the agent's LiteLLM virtual key so it's actually ALLOWED to use
    # the new model — without this the change only updates taOS's record and
    # LiteLLM would 403 the new model. The key value is unchanged, so no
    # container restart/env push is needed; the framework's /v1/models (with
    # this key) reflects the new permitted set immediately. (Routing-only mode
    # without a key DB is a no-op.) Pushing model.primary into the framework
    # config + reverse reconcile from the framework are tracked in #570.
    proxy = getattr(request.app.state, "llm_proxy", None)
    llm_key = agent.get("llm_key")
    key_rescoped = False
    if proxy is not None:
        if not llm_key:
            from tinyagentos.agent_keys import re_mint_agent_key

            llm_key = await re_mint_agent_key(
                name, agent, proxy, config, config.config_path, models=permitted
            )
        if llm_key:
            try:
                key_rescoped = await proxy.update_agent_key(llm_key, permitted)
            except Exception:
                logger.exception("update_agent_model: re-scoping key for %s failed", name)
        if not key_rescoped:
            # Key re-scope failed (e.g. provider type mismatch after model
            # change).  Discard the stale per-agent key so the deployer
            # falls back to the master key on the next deploy — a stale
            # scope would cause LiteLLM to 403 the new model.
            logger.warning(
                "update_agent_model: re-scope failed for %s — "
                "discarding stale per-agent key (will fall back to master key)",
                name,
            )
            agent["llm_key"] = None
            # Persist the discard: the earlier save_config_locked ran before the
            # re-scope, so without this the stale key survives on disk and the
            # next deploy would still use it.
            await save_config_locked(config, config.config_path)

    framework = agent.get("framework")
    if framework in ("openclaw", "hermes"):
        from tinyagentos.framework_model_sync import push_model_config_to_framework
        try:
            await push_model_config_to_framework(name, framework, agent["model"], permitted)
        except Exception:
            logger.exception("model sync: pushing framework config for %s failed", name)

    result = {
        "status": "updated",
        "name": name,
        "model": model_id,
        "permitted": permitted,
        "resumed": was_paused,
        "location": location.kind,
        "key_rescoped": key_rescoped,
    }
    warning = _small_context_warning(getattr(request.app.state, "registry", None), model_id)
    if warning:
        result["warning"] = warning
    return result


@router.get("/api/agents/{name}/permitted-models")
async def get_permitted_models(request: Request, name: str):
    """Return the permitted model set and current primary for an agent."""
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    permitted = [m for m in (agent.get("permitted_models") or [agent.get("model")]) if m]
    return {"permitted": permitted, "current": agent.get("model")}


class PermittedModelsUpdate(BaseModel):
    models: list[str]


@router.put("/api/agents/{name}/permitted-models")
async def set_permitted_models(request: Request, name: str, body: PermittedModelsUpdate, user: CurrentUser = Depends(current_user)):
    """Set the permitted model set for an agent and re-scope its LiteLLM key."""
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)

    if not body.models:
        return JSONResponse({"error": "models must not be empty"}, status_code=400)

    for _requested in body.models:
        rejection = _reject_non_chat_model((_requested or "").strip())
        if rejection is not None:
            return rejection

    # Build the final set up front — the current primary must always be a
    # member — so it is validated alongside the requested models. Otherwise an
    # unreachable current model could be injected into the key scope unchecked.
    permitted = list(body.models)
    current = agent.get("model")
    if current and current not in permitted:
        permitted = [current, *permitted]

    from tinyagentos.cluster.model_resolver import (
        describe_downloaded_backend_down,
        resolve_model_location,
    )

    for model_id in permitted:
        location = resolve_model_location(request, model_id)
        if location.kind == "downloaded_backend_down":
            return JSONResponse(
                {
                    "error": describe_downloaded_backend_down(location, model_id),
                    "model": model_id,
                    "backend": location.backend_id,
                },
                status_code=409,
            )
        if location.kind == "not_found":
            return JSONResponse(
                {"error": f"model '{model_id}' is not reachable anywhere in the cluster right now.", "model": model_id},
                status_code=409,
            )

    agent["permitted_models"] = permitted
    await save_config_locked(config, config.config_path)

    proxy = getattr(request.app.state, "llm_proxy", None)
    llm_key = agent.get("llm_key")
    key_rescoped = False
    if proxy is not None:
        if not llm_key:
            from tinyagentos.agent_keys import re_mint_agent_key

            llm_key = await re_mint_agent_key(
                name, agent, proxy, config, config.config_path, models=permitted
            )
        if llm_key:
            try:
                key_rescoped = await proxy.update_agent_key(llm_key, permitted)
            except Exception:
                logger.exception("set_permitted_models: re-scoping key for %s failed", name)

    framework = agent.get("framework")
    if framework in ("openclaw", "hermes"):
        from tinyagentos.framework_model_sync import push_model_config_to_framework
        try:
            await push_model_config_to_framework(name, framework, agent["model"], permitted)
        except Exception:
            logger.exception("model sync: pushing framework config for %s failed", name)

    return {
        "status": "updated",
        "name": name,
        "permitted": permitted,
        "current": agent.get("model"),
        "key_rescoped": key_rescoped,
    }

def _budget_store_for_request(request: Request):
    from tinyagentos.agent_budget_store import AgentBudgetStore, default_budget_path

    store = getattr(request.app.state, "agent_budget_store", None)
    if store is None:
        data_dir = request.app.state.data_dir
        store = AgentBudgetStore(default_budget_path(data_dir))
        request.app.state.agent_budget_store = store
    return store


def _budget_response(agent_name: str, rec: dict | None) -> dict:
    if rec is None:
        return {"agent": agent_name, "max_budget_usd": None, "spend_usd": 0.0}
    return {"agent": rec["agent"], "max_budget_usd": rec["max_budget_usd"], "spend_usd": rec["spend_usd"]}


@router.get("/api/agents/{name}/budget", dependencies=[Depends(_require_agent_access)])
async def get_agent_budget(request: Request, name: str):
    """Return an agent's LLM budget cap and current spend."""
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    store = _budget_store_for_request(request)
    return _budget_response(name, await asyncio.to_thread(store.get, name))


class AgentBudgetUpdate(BaseModel):
    max_budget_usd: float | None


@router.put("/api/agents/{name}/budget")
async def set_agent_budget(request: Request, name: str, body: AgentBudgetUpdate, user: CurrentUser = Depends(current_user)):
    """Set (or clear, with null) an agent's LLM budget cap."""
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    if body.max_budget_usd is not None and (
        not math.isfinite(body.max_budget_usd) or body.max_budget_usd < 0
    ):
        return JSONResponse(
            {"error": "max_budget_usd must be null or a finite non-negative number"},
            status_code=400,
        )
    store = _budget_store_for_request(request)
    await asyncio.to_thread(store.set_budget, name, body.max_budget_usd)
    return _budget_response(name, await asyncio.to_thread(store.get, name))


@router.post("/api/agents/{name}/budget/reset")
async def reset_agent_budget(request: Request, name: str, user: CurrentUser = Depends(current_user)):
    """Zero an agent's recorded spend, keeping its cap in place."""
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    store = _budget_store_for_request(request)
    await asyncio.to_thread(store.reset_spend, name)
    return _budget_response(name, await asyncio.to_thread(store.get, name))


@router.get("/api/agents/{name}/wake-budget")
async def get_agent_wake_budget(request: Request, name: str):
    """Return an agent's resolved wake budget, today's consumption, and next
    scheduled wake epoch.

    Consumption is summed across all of the agent's project keys (per-agent
    semantics) so the reported figures are accurate even when the agent holds
    no current task.
    """
    from pathlib import Path

    from tinyagentos.wake_budget import get_agent_consumption, get_next_scheduled_wake, resolve_budget
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    agent_id = agent.get("id") or name
    data_dir = Path(request.app.state.data_dir)
    budget = resolve_budget(agent_id, None, config)
    consumption = get_agent_consumption(data_dir, agent_id)
    next_wake = get_next_scheduled_wake(data_dir, agent_id, None, config)
    return {
        "agent": name,
        "budget": budget,
        "consumed": consumption["scheduled"],
        "remaining": max(0, budget - consumption["scheduled"]),
        "next_wake_epoch": next_wake,
        "date": consumption["date"],
    }
