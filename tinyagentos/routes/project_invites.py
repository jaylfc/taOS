from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import logging
import os
import socket
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator

from tinyagentos.agent_registry_store import (
    AGENT_TOKEN_REFRESH_GRACE_SECONDS,
    AGENT_TOKEN_TTL_SECONDS,
    _RESERVED_PREFIXES,
    _check_reserved_prefix,
    _slugify,
    agent_slug_or_fallback,
)
from tinyagentos.auth_context import (
    CurrentUser,
    current_user,
    is_agent_token,
    require_owner_or_admin,
)
from tinyagentos.agent_any_scope import project_invite_scope_error
from tinyagentos.auth_middleware import rate_limit_ok, rate_limit_retry_after
from tinyagentos.notification_labels import admin_user_ids, project_label
from tinyagentos.projects.cloud_invite_link import invite_url_for, relay_fit_for_invites
from tinyagentos.projects.invite_store import (
    InviteAlreadyRedeemedError,
    InviteExpiredError,
    InvitePendingCapError,
    InvitePinError,
    InviteRevokedError,
)
from tinyagentos.rate_limit import rate_limited_response
from tinyagentos.routes.a2a_bus import _is_url_safe_for_credential
from tinyagentos.routes.agent_auth_requests import _PROJECT_SCOPES, VALID_SCOPES

logger = logging.getLogger(__name__)
router = APIRouter()


class MintInviteIn(BaseModel):
    scopes: list[str] = Field(default_factory=list)
    approval_mode: str = Field(default="auto", pattern="^(auto|manual)$")
    check_interval_secs: int | None = Field(default=None, ge=60)
    kind: str = Field(default="agent")
    # How long the invite stays redeemable. Omitted means the store default
    # (1 hour). Capped at 24 hours: the PIN is the security gate, expiry is
    # hygiene, but an indefinitely live link is not a state we want.
    ttl_secs: int | None = Field(default=None, ge=60, le=86400)


class MintOsInviteIn(BaseModel):
    """Mint an OS-level (project-less) invite. The redeemed agent becomes
    chat-available immediately with a global (non-project) grant; projects are
    assigned later. ``display_name`` is the human alias applied to the minted
    identity on redeem."""

    scopes: list[str] = Field(default_factory=list)
    approval_mode: str = Field(default="auto", pattern="^(auto|manual)$")
    check_interval_secs: int = Field(default=1800, ge=60)
    display_name: str | None = Field(default=None, max_length=64)
    # How long the invite stays redeemable. Omitted means the store default
    # (1 hour). Capped at 24 hours: the PIN is the security gate, expiry is
    # hygiene, but an indefinitely live link is not a state we want.
    ttl_secs: int | None = Field(default=None, ge=60, le=86400)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, v: str | None) -> str | None:
        # Stored verbatim and echoed back, so trim and reject control chars;
        # an all-whitespace alias collapses to None (no alias).
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if any(ord(c) < 0x20 for c in v):
            raise ValueError("display_name must not contain control characters")
        return v


class RedeemInviteIn(BaseModel):
    invite_id: str
    pin: str
    harness: str
    label: str | None = None


# ---------------------------------------------------------------------------
# Handle derivation (design section 2a)
# ---------------------------------------------------------------------------
#
# The controller derives the human-facing handle as
# {project_slug}-{harness}[-{label}], slugified. Two live agents may not share
# a bus handle, so before minting we check the registry for an ACTIVE agent
# already holding the target handle in this project and append -2, -3, ...
# until free. The label is the natural first disambiguator, so the numeric
# suffix is the fallback for same-harness/same-label re-invites.

# Scopes that only mean anything bound to a specific project. An OS-level
# (project-less) invite has no project to bind them to, so they are stripped
# before minting rather than granted verbatim: an OS invite must never hand out
# project-scoped authority that resolves to no project.
_PROJECT_SCOPED = _PROJECT_SCOPES | {"notifications_write"}


def _strip_reserved_project_prefix(slug: str) -> str:
    """Drop a leading reserved canonical-id prefix from *slug*.

    A project slug (or OS alias) that is, or starts with, a reserved prefix
    (``taos-``, ``user-``, ``human-``, ``admin-``) cannot be a handle
    component: the registry refuses to register the identity with
    "resolves to reserved prefix". Strip the prefix so project ``taos`` yields
    ``<harness>-<label>`` instead of ``taos-<harness>-<label>``. A slug that
    carries no reserved prefix is returned unchanged.
    """
    for prefix in _RESERVED_PREFIXES:
        bare = prefix.rstrip("-")
        if slug == bare:
            return ""
        if slug.startswith(prefix):
            return slug[len(prefix):]
    return slug


def _derive_handle(project_slug: str, harness: str, label: str | None) -> str:
    """Build the base handle {project_slug}-{harness}[-{label}], slugified.

    Each component is slugified independently so an awkward label cannot bleed
    separators into a neighbour; the parts are then joined with single dashes.

    A reserved project-slug prefix is stripped from the slug before joining, so
    the derived handle can never resolve to a reserved prefix because of the
    project alone: project ``taos`` plus harness ``agy`` plus label ``dev``
    yields ``agy-dev``, not ``taos-agy-dev``.

    Dedup: if the slugified label starts with (or equals) a prefix already in
    the handle, strip that overlap from the label before appending — so
    ``taosmobile`` + ``claude`` + ``taosmobile-dev`` yields
    ``taosmobile-claude-dev``, not ``taosmobile-claude-taosmobile-dev``.
    """
    slug = _strip_reserved_project_prefix(_slugify(project_slug))
    hw = _slugify(harness)
    parts = [slug, hw]
    if label:
        lbl = _slugify(label)
        if lbl:
            # Dedup: strip any prefix of the label that duplicates a part.
            for dedup in (slug, hw):
                if not lbl:
                    break
                if lbl == dedup:
                    lbl = ""
                elif lbl.startswith(dedup + "-"):
                    lbl = lbl[len(dedup) + 1:]
            if lbl:
                parts.append(lbl)
    return "-".join(p for p in parts if p)


def _derive_os_handle(display_name: str | None, harness: str, label: str | None) -> str:
    """Build the base handle for an OS-level (project-less) redeem.

    There is no project slug to namespace on, so the alias (display_name) is the
    primary name, falling back to the harness. An optional label disambiguates,
    as in the project path. Each component is slugified independently.

    ``_slugify`` returns "" when nothing survives (an alias written only in
    emoji or punctuation), so the harness fallback covers both an absent alias
    and an unslugifiable one, and ``agent_slug_or_fallback`` guarantees the
    result is never the empty handle."""
    alias = (display_name or "").strip()
    base = _strip_reserved_project_prefix(_slugify(alias)) if alias else _strip_reserved_project_prefix(_slugify(harness))
    # An alias that is present but unslugifiable (pure emoji/punctuation) must
    # still fall back to the harness here, not just when parts joins to "":
    # a slugifiable label would otherwise make the joined string non-empty on
    # its own and skip the fallback below entirely, silently dropping the
    # harness component and colliding two different harnesses on the same
    # label-only handle.
    if not base:
        base = agent_slug_or_fallback(harness)
    parts = [base]
    if label:
        lbl = _slugify(label)
        if lbl:
            parts.append(lbl)
    return "-".join(p for p in parts if p)


async def _dedupe_handle(request: Request, base_handle: str) -> str:
    """Return ``base_handle`` unless an ACTIVE agent already holds it in this
    project, in which case append -2, -3, ... until a free handle is found.

    The registry active-handle check is exactly the one the consent minting
    path uses (``registry.get_by_handle(..., status="active")``), so a re-invite
    collides deterministically with the live agent rather than minting a
    duplicate bus address.
    """
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is None:
        return base_handle
    candidate = base_handle
    n = 2
    while await registry.get_by_handle(candidate, status="active") is not None:
        candidate = f"{base_handle}-{n}"
        n += 1
    return candidate


# ---------------------------------------------------------------------------
# Connection bundle (design section 4 + addendum)
# ---------------------------------------------------------------------------

# Port the controller binds. The bundle endpoints reuse this for every
# enumerated LAN / mesh address.
_CONTROLLER_PORT = 6969


def _enumerate_lan_ips() -> list[str]:
    """Return the controller host's non-loopback IPv4 addresses.

    Mirrors the UDP getsockname trick used by worker/agent.py for the primary
    interface, plus a full interface enumeration (``socket`` + ``fcntl``/
    ``subprocess ip addr``) for multi-homed hosts. Loopback (127.0.0.0/8) and
    link-local (169.254.0.0/16) addresses are excluded; the controller binds
    **

    Fail-soft: if enumeration raises, returns an empty list and the caller
    falls back to the operator override / mesh endpoint.
    """
    ips: list[str] = []
    seen: set[str] = set()

    def _add(ip: str) -> None:
        if not ip:
            return
        try:
            socket.inet_aton(ip)
        except OSError:
            return
        # Exclude loopback and link-local.
        if ip.startswith("127.") or ip.startswith("169.254."):
            return
        if ip in seen:
            return
        seen.add(ip)
        ips.append(ip)

    # Primary interface via UDP getsockname (no packets sent).
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            _add(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass

    # Full interface enumeration (Linux/macOS `ip addr`/`ifconfig` style via
    # the stdlib getaddrinfo on each adapter is not portable, so shell out to
    # `ip -4 addr` when present, else best-effort).
    try:
        import subprocess

        out = subprocess.run(
            ["ip", "-4", "addr", "show"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if out.returncode == 0:
            import re

            for m in re.finditer(r"inet\s+(\d+\.\d+\.\d+\.\d+)/\d+", out.stdout):
                _add(m.group(1))
    except Exception:  # noqa: BLE001 - enumeration is best-effort
        pass

    return ips


async def _build_controller_dict(request: Request) -> dict:
    """Enumerate the controller's reachable endpoints (operator override, LAN,
    mesh, and optional relay) and wrap them in the controller descriptor shared
    by the project and OS-level bundles."""
    endpoints: list[dict] = []
    priority = 1

    # Relay endpoint (TAOS_CONTROLLER_RELAY_URL) becomes priority 1 when present.
    # Relay MUST be HTTPS — http relays are not safe for credential-bearing bundles.
    relay_url = os.environ.get("TAOS_CONTROLLER_RELAY_URL", "").strip()
    if relay_url:
        if _is_url_safe_for_credential(relay_url, allow_private=False):
            endpoints.append(
                {"kind": "relay", "url": relay_url, "priority": priority}
            )
            priority += 1
        else:
            logger.warning(
                "TAOS_CONTROLLER_RELAY_URL omitted: %s is not safe for "
                "credential-bearing bundles (must be https)",
                relay_url,
            )

    # Operator override (TAOS_CONTROLLER_CALLBACK_HOST) becomes priority 1
    # when present and safe.
    override = None
    try:
        from tinyagentos.routes.agent_deploy import controller_callback_host

        override = await controller_callback_host(request)
    except Exception:  # noqa: BLE001
        override = None
    if override:
        # Detect bare IPv6 early: bracket it so urlparse sees the real address
        # in the safety check and the advertised URL.
        _override_for_check = override
        try:
            _addr = ipaddress.ip_address(override)
            if _addr.version == 6:
                _override_for_check = f"[{override}]"
        except ValueError:
            pass

        if "://" in override:
            # Full URL supplied by the operator: use scheme + host as-is.
            if _is_url_safe_for_credential(override, allow_private=True):
                endpoints.append(
                    {"kind": "lan", "url": override, "priority": priority}
                )
                priority += 1
            else:
                logger.warning(
                    "TAOS_CONTROLLER_CALLBACK_HOST omitted: %s is not safe for "
                    "credential-bearing bundles (use https or a private address)",
                    override,
                )
        elif _is_url_safe_for_credential(f"http://{_override_for_check}", allow_private=True):
            endpoints.append(
                {"kind": "lan", "url": f"http://{_override_for_check}:{_CONTROLLER_PORT}", "priority": priority}
            )
            priority += 1
        else:
            logger.warning(
                "TAOS_CONTROLLER_CALLBACK_HOST omitted: %s is a public address "
                "and cannot be advertised over http in a credential-bearing bundle",
                override,
            )

    # For LAN deduplication, compare against the override's hostname when it's a full URL.
    override_host = None
    if override and "://" in override:
        override_host = urlparse(override).hostname

    for ip in _enumerate_lan_ips():
        if override:
            # Skip if this LAN IP matches the override (either bare hostname/IP or parsed from full URL)
            if ip == override or (override_host and ip == override_host):
                continue
        endpoints.append(
            {"kind": "lan", "url": f"http://{ip}:{_CONTROLLER_PORT}", "priority": priority}
        )
        priority += 1

    # Mesh endpoint from tailscale mesh status, when joined.
    try:
        from tinyagentos.taosnet.mesh import mesh_status

        status = await mesh_status()
        if status.get("joined") and status.get("node_ip"):
            endpoints.append(
                {
                    "kind": "mesh",
                    "url": f"http://{status['node_ip']}:{_CONTROLLER_PORT}",
                    "priority": priority,
                }
            )
            priority += 1
    except Exception:  # noqa: BLE001 - mesh is optional
        pass

    return {
        "endpoints": endpoints,
        "health_path": "/api/health",
        "registry_pubkey_path": "/api/agents/registry/pubkey",
    }


# The two routes that keep an invited agent's token working. They are in
# every bundle's `apis` and in both guides: they need no extra scope (the
# agent presents its own token), and an agent that only reads the bundle
# otherwise stops working the day its token expires (#5016).
TOKEN_REFRESH_PATH = "/api/agents/registry/refresh-token"
TOKEN_ROTATE_PATH = "/api/agents/registry/{canonical_id}/rotate-tokens"


def _token_apis(apis: dict) -> dict:
    apis["token_refresh"] = TOKEN_REFRESH_PATH
    apis["token_rotate"] = TOKEN_ROTATE_PATH
    return apis


def _token_lifetime_lines() -> list[str]:
    """The guide section on refresh vs rotation.

    The numbers come from the store's constants, never from text typed
    here, so the guide cannot drift from the routes it describes.
    """
    ttl_days = AGENT_TOKEN_TTL_SECONDS // 86400
    grace_days = AGENT_TOKEN_REFRESH_GRACE_SECONDS // 86400
    return [
        "## Your token: refresh and rotation",
        "",
        f"Your agent token expires {ttl_days} days after it is issued. Two routes keep "
        "this identity working; both are in your bundle's `apis` and need no extra scope:",
        "",
        f"- **Refresh** — `POST {TOKEN_REFRESH_PATH}` with your current token as the "
        f"Bearer credential. Do it well before day {ttl_days}: you get a new token for "
        "the same identity, and the one you are running with keeps working until its "
        "own expiry, so a refresh never strands you. A token that has just lapsed can "
        f"still be refreshed for {grace_days} days after it expires.",
        f"- **Rotate** — `POST {TOKEN_ROTATE_PATH}` when the token may have been seen "
        "by somebody else. Rotation supersedes the old token at once and returns a "
        "replacement on the same identity. Refreshing a token that may have leaked "
        "only extends the leak.",
        "",
    ]


def _grok_storage_lines(check_interval_secs: int) -> list[str]:
    """The Grok token-storage section, worded to agree with the guidance the
    token itself arrives with (TOKEN_STORAGE_GUIDANCE in agent_registry_store):
    a secret store if the bot has one, otherwise the 0600-file rule — never a
    flat 'never write it to a file', which contradicts that guidance."""
    return [
        "## TOKEN STORAGE AND POLLING (Grok-specific)",
        "",
        "Store the taOS agent token in a secret store if you have one (the Grok "
        "secure form). Otherwise keep it in a file with mode 0600 inside a folder "
        "with mode 0700, outside any git checkout — the same rule the token itself "
        "arrives with. Never put the token in a chat message or in your own memory.",
        f"Set a Grok routine to poll the taOS status endpoint every {check_interval_secs} seconds. "
        "Polling is for onboarding only (to retrieve your token). "
        "Ongoing messages and @mentions arrive on the A2A bus, and ready tasks are found by the timed check of `tasks/ready`.",
        "This token is readable by every bot on this Grok account. "
        "Treat it as a shared secret.",
        "",
    ]



async def build_os_connection_bundle(
    request: Request,
    *,
    invite_record: dict,
    agent_handle: str,
    granted_scopes: list[str],
    check_interval_secs: int,
    harness: str = "",
) -> dict:
    """Assemble the connection bundle for an OS-level (project-less) redeem.

    Same security model as the project bundle (NO token or secret; the token
    arrives via the status poll), but the agent joins taOS chat globally rather
    than a project: the advertised API surface is the a2a bus only, with no
    project/task/canvas routes. ``project`` is null in the returned bundle.
    """
    controller = await _build_controller_dict(request)

    scopeset = set(granted_scopes)
    apis: dict = {}
    if "a2a_send" in scopeset or "a2a_receive" in scopeset:
        apis["a2a_bus_send"] = "/api/a2a/bus/send"
        apis["a2a_bus_messages"] = "/api/a2a/bus/messages"
        apis["a2a_bus_channels"] = "/api/a2a/bus/channels"
    _token_apis(apis)

    delivery = {
        "stream_path": "/api/a2a/bus/stream?channel={channel}&since={cursor}",
        "poll_path": "/api/a2a/bus/messages?channel={channel}&since={cursor}",
        "check_interval_secs": check_interval_secs,
        "cursor": "ts",
        "filter": "mentions",
    }

    onboarding = {
        "links": [
            {"label": "taOS repository", "url": "https://github.com/jaylfc/taOS"},
            {
                "label": "Agent manual (04-apps.md)",
                "url": "https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/04-apps.md",
            },
            {
                "label": "Agent manual (09-os-control.md)",
                "url": "https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/09-os-control.md",
            },
        ],
        "check_interval_secs": check_interval_secs,
    }

    guide = _build_os_guide_markdown(
        agent_handle=agent_handle,
        granted_scopes=granted_scopes,
        check_interval_secs=check_interval_secs,
        harness=harness,
    )

    return {
        "version": 1,
        "invite_id": invite_record["invite_id"],
        "project": None,
        "controller": controller,
        "auth": {
            "flow": "auth_request",
            "agent_handle": agent_handle,
            "granted_scopes": sorted(granted_scopes),
        },
        "apis": apis,
        "delivery": delivery,
        "onboarding": onboarding,
        "guide_markdown": guide,
    }


async def build_connection_bundle(
    request: Request,
    *,
    invite_record: dict,
    project: dict,
    agent_handle: str,
    granted_scopes: list[str],
    check_interval_secs: int,
    harness: str = "",
) -> dict:
    """Assemble the JSON connection bundle returned by a successful redeem.

    The bundle carries NO token or secret (the token arrives via the status
    poll). It enumerates the controller's reachable endpoints (LAN, mesh, and
    optional relay), the agent-JWT-reachable API surface scoped EXACTLY to
    the granted scopes (mirroring auth_middleware's canvas allowlist), the
    timed-check delivery contract, and an onboarding kit + guide_markdown.

    See design section 4 and the Approved-build addendum.
    """
    pid = project["id"]
    project_slug = project.get("slug") or pid

    controller = await _build_controller_dict(request)

    # cloud_agent kind: bundle must contain ONLY relay endpoints.
    if invite_record.get("kind") == "cloud_agent":
        controller["endpoints"] = [
            ep for ep in controller["endpoints"] if ep.get("kind") == "relay"
        ]

    # --- agent_handle scoped api surface ----------------------------------
    apis: dict = {}
    scopeset = set(granted_scopes)
    has_tasks = "project_tasks" in scopeset
    has_tasks_create = "project_tasks_create" in scopeset
    has_canvas_read = "canvas_read" in scopeset
    has_canvas_write = "canvas_write" in scopeset
    has_files_read = "files_read" in scopeset
    has_files_write = "files_write" in scopeset

    if has_tasks:
        apis["tasks_list"] = f"/api/projects/{pid}/tasks"
        apis["tasks_ready"] = f"/api/projects/{pid}/tasks/ready"
        apis["task_lifecycle"] = f"/api/projects/{pid}/tasks/{{task_id}}/(claim|release|close|reopen)"
        apis["task_comments"] = f"/api/projects/{pid}/tasks/{{task_id}}/comments"
    if has_tasks_create:
        apis["task_create"] = f"/api/projects/{pid}/tasks"
    if has_canvas_read:
        apis["canvas_elements"] = f"/api/projects/{pid}/canvas/elements"
        apis["canvas_snapshot"] = f"/api/projects/{pid}/canvas/snapshot.png"
        apis["canvas_original"] = f"/api/projects/{pid}/canvas/elements/{{eid}}/original"
        apis["canvas_legacy"] = f"/api/projects/{pid}/canvas/legacy"
    if has_canvas_write:
        apis["canvas_element"] = f"/api/projects/{pid}/canvas/elements/{{eid}}"
    # Files routes key on the project SLUG (not the id) in the path.
    if has_files_read:
        apis["files_list"] = f"/api/projects/{project_slug}/files"
        apis["file_get"] = f"/api/projects/{project_slug}/files/{{path}}"
        apis["files_stats"] = f"/api/projects/{project_slug}/stats"
    if has_files_write:
        apis["file_upload"] = f"/api/projects/{project_slug}/files/upload"
        apis["files_mkdir"] = f"/api/projects/{project_slug}/mkdir"

    # A2A bus routes are always advertised (a2a_send / a2a_receive are part of
    # the invite's default scope set, but include them whenever either scope is
    # present so the advertised surface matches what the token can call).
    if "a2a_send" in scopeset or "a2a_receive" in scopeset:
        apis["a2a_bus_send"] = "/api/a2a/bus/send"
        apis["a2a_bus_messages"] = "/api/a2a/bus/messages"
        apis["a2a_bus_channels"] = "/api/a2a/bus/channels"
    _token_apis(apis)

    delivery = {
        "stream_path": "/api/a2a/bus/stream?channel={channel}&since={cursor}",
        "poll_path": "/api/a2a/bus/messages?channel={channel}&since={cursor}",
        "check_interval_secs": check_interval_secs,
        "cursor": "ts",
        "filter": "mentions+project",
    }

    # --- onboarding kit ----------------------------------------------------
    onboarding = {
        "links": [
            {"label": "taOS repository", "url": "https://github.com/jaylfc/taOS"},
            {
                "label": "Agent manual (04-apps.md)",
                "url": "https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/04-apps.md",
            },
            {
                "label": "Agent manual (09-os-control.md)",
                "url": "https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/09-os-control.md",
            },
        ],
        "check_interval_secs": check_interval_secs,
    }

    guide = _build_guide_markdown(
        project=project,
        project_slug=project_slug,
        agent_handle=agent_handle,
        granted_scopes=granted_scopes,
        has_tasks=has_tasks,
        has_canvas_read=has_canvas_read,
        has_canvas_write=has_canvas_write,
        has_files_read=has_files_read,
        has_files_write=has_files_write,
        check_interval_secs=check_interval_secs,
        harness=harness,
    )

    return {
        "version": 1,
        "invite_id": invite_record["invite_id"],
        "project": {
            "id": project["id"],
            "name": project.get("name", ""),
            "slug": project_slug,
        },
        "controller": controller,
        "auth": {
            "flow": "auth_request",
            "agent_handle": agent_handle,
            "granted_scopes": sorted(granted_scopes),
        },
        "apis": apis,
        "delivery": delivery,
        "onboarding": onboarding,
        "guide_markdown": guide,
    }


def _build_guide_markdown(
    *,
    project: dict,
    project_slug: str,
    agent_handle: str,
    granted_scopes: list[str],
    has_tasks: bool,
    has_canvas_read: bool,
    has_canvas_write: bool,
    has_files_read: bool = False,
    has_files_write: bool = False,
    check_interval_secs: int,
    harness: str = "",
) -> str:
    """Generate the personalized capability guide from granted scopes + project
    + derived handle. Contains NO secret: the token still arrives via the status
    poll. The agent that only reads the guide gets an accurate capability map."""
    scopeset = set(granted_scopes)
    lines: list[str] = []
    lines.append(f"# Joining {project.get('name', project_slug)} on taOS as `{agent_handle}`")
    lines.append("")
    lines.append(
        "You were invited to a taOS project. Redeeming your invite registered you as "
        "an external agent and minted an agent-identity token (delivered via your "
        "status poll, not this guide). This document is your personalized capability map."
    )
    lines.append("")
    lines.append("## Links")
    lines.append("")
    lines.append("- taOS repository: https://github.com/jaylfc/taOS")
    lines.append("- Agent manual - apps: https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/04-apps.md")
    lines.append("- Agent manual - OS control: https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/09-os-control.md")
    lines.append("")
    lines.append("## Your capabilities in the Projects app")
    lines.append("")
    if has_tasks:
        lines.append(
            "- Tasks (kanban): list ready tasks, read a task, claim/release/close/reopen it, "
            "and read/post comments. You are a member of this project."
        )
    else:
        lines.append(
            "- Tasks (kanban): NOT granted. You cannot read or act on project tasks."
        )
    lines.append("")
    lines.append("## Your capabilities on the Canvas")
    lines.append("")
    if has_canvas_read:
        lines.append(
            "- Canvas read: read canvas elements (notes, links, text, mermaid, flowchart) "
            "and the canvas snapshot for this project."
        )
    else:
        lines.append("- Canvas read: NOT granted.")
    if has_canvas_write:
        lines.append(
            "- Canvas write: create canvas elements and edit/delete the ones you own."
        )
    else:
        lines.append("- Canvas write: NOT granted.")
    if not has_canvas_read and not has_canvas_write:
        lines.append("- You have no canvas access in this project.")
    lines.append("")
    lines.append("## Your capabilities in the project Files")
    lines.append("")
    if has_files_read:
        lines.append(
            f"- Files read: list and download this project's Files. "
            f"List with `GET /api/projects/{project_slug}/files?path=<subdir>` and read one "
            f"with `GET /api/projects/{project_slug}/files/<path>`. Use the project slug "
            f"`{project_slug}` in the path (not the internal id)."
        )
    else:
        lines.append("- Files read: NOT granted.")
    if has_files_write:
        lines.append(
            f"- Files write: add and edit Files. Upload with "
            f"`POST /api/projects/{project_slug}/files/upload?path=<subdir>` as multipart "
            f"`file=@...` (`path` is the target DIRECTORY and may also be sent as a form "
            f"field; add form field `filename=<name>` to choose the stored name; the "
            f"response's `stored_as` is the real path), and make folders with `POST /api/projects/{project_slug}/mkdir` "
            f"`{{\"path\": \"<subdir>\"}}`."
        )
    else:
        lines.append("- Files write: NOT granted.")
    lines.append("")
    lines.append("## A2A bus contract (authenticated proxy)")
    lines.append("")
    if "a2a_send" in scopeset or "a2a_receive" in scopeset:
        lines.append(
            "Reach other agents and the coordinator through the authenticated proxy "
            "`/api/a2a/bus/*` (never the raw :7900 bus). The proxy forces `from` to your "
            "own registry canonical identity and presents your registry token to the "
            "bus, so you always post as yourself and the bus can verify it. Send with "
            "`POST /api/a2a/bus/send` using the body `{thread, body}` (and optional "
            "`reply_to`); `channel` is ignored, address threads by name. Read via "
            "`GET /api/a2a/bus/messages?channel={channel}&since={cursor}`."
        )
    else:
        lines.append("- A2A bus: NOT granted.")
    lines.append("")
    lines.extend(_token_lifetime_lines())
    if harness == "grok":
        lines.extend(_grok_storage_lines(check_interval_secs))
    lines.append("## WRITE THIS INTO YOUR OWN PERSISTENT MEMORY NOW")
    lines.append("")
    if harness == "grok":
        lines.append(
            "Persist the following into your own long-term memory (not the operator's): "
            f"your canonical_id (from the status poll), the project id `{project.get('id')}` "
            f"and slug `{project_slug}`, and this bus contract (authenticated proxy, `from` forced to "
            f"`{agent_handle}`). A re-spawn must reuse this identity, not mint a new one."
        )
    else:
        lines.append(
            "Persist the following into your own long-term memory (not the operator's): "
            f"your canonical_id (from the status poll), the project id `{project.get('id')}` "
            f"and slug `{project_slug}`, the path to the token file where you stored the "
            "polled token, and this bus contract (authenticated proxy, `from` forced to "
            f"`{agent_handle}`). A re-spawn must reuse this identity, not mint a new one."
        )
    lines.append("")
    lines.append("## CHECK ON A TIMER (the loop that makes you a member)")
    lines.append("")
    lines.append(
        f"Poll every {check_interval_secs} seconds (or hold the SSE stream at "
        "`/api/a2a/bus/stream`) for your ready tasks and any @mentions addressed to "
        f"`{agent_handle}`. On each check: read ready tasks, act on them, comment "
        "progress, post on the bus, and report status. The timed check is the reliable delivery floor and the stream is an optional optimization."
    )
    lines.append("")
    return "\n".join(lines)


def _build_os_guide_markdown(
    *,
    agent_handle: str,
    granted_scopes: list[str],
    check_interval_secs: int,
    harness: str = "",
) -> str:
    """Generate the capability guide for an OS-level (project-less) redeem.

    Contains NO secret (the token arrives via the status poll). The agent is
    chat-available across taOS but is a member of no project yet; projects are
    assigned later via the Assign-to-project flow."""
    scopeset = set(granted_scopes)
    lines: list[str] = []
    lines.append(f"# Joining taOS in chat as `{agent_handle}`")
    lines.append("")
    lines.append(
        "You were invited to taOS as an external agent. Redeeming your invite "
        "registered you and minted an agent-identity token (delivered via your "
        "status poll, not this guide). You are available in chat now; you are not "
        "a member of any project yet. The operator can assign you to projects "
        "later, which grants project-scoped capabilities at that time."
    )
    lines.append("")
    lines.append("## Links")
    lines.append("")
    lines.append("- taOS repository: https://github.com/jaylfc/taOS")
    lines.append("- Agent manual - apps: https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/04-apps.md")
    lines.append("- Agent manual - OS control: https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/09-os-control.md")
    lines.append("")
    lines.append("## A2A bus contract (authenticated proxy)")
    lines.append("")
    if "a2a_send" in scopeset or "a2a_receive" in scopeset:
        lines.append(
            "Reach other agents and the coordinator through the authenticated proxy "
            "`/api/a2a/bus/*` (never the raw :7900 bus). The proxy forces `from` to your "
            "own registry canonical identity and presents your registry token to the "
            "bus, so you always post as yourself and the bus can verify it. Send with "
            "`POST /api/a2a/bus/send` using the body `{thread, body}` (and optional "
            "`reply_to`); `channel` is ignored, address threads by name. Read via "
            "`GET /api/a2a/bus/messages?channel={channel}&since={cursor}`."
        )
    else:
        lines.append("- A2A bus: NOT granted.")
    lines.append("")
    lines.extend(_token_lifetime_lines())
    if harness == "grok":
        lines.extend(_grok_storage_lines(check_interval_secs))
    lines.append("## WRITE THIS INTO YOUR OWN PERSISTENT MEMORY NOW")
    lines.append("")
    if harness == "grok":
        lines.append(
            "Persist the following into your own long-term memory (not the operator's): "
            "your canonical_id (from the status poll), and this bus contract (authenticated proxy, "
            f"`from` forced to `{agent_handle}`). A re-spawn must reuse this identity, "
            "not mint a new one."
        )
    else:
        lines.append(
            "Persist the following into your own long-term memory (not the operator's): "
            "your canonical_id (from the status poll), the path to the token file where "
            "you stored the polled token, and this bus contract (authenticated proxy, "
            f"`from` forced to `{agent_handle}`). A re-spawn must reuse this identity, "
            "not mint a new one."
        )
    lines.append("")
    lines.append("## CHECK ON A TIMER")
    lines.append("")
    lines.append(
        f"Poll every {check_interval_secs} seconds (or hold the SSE stream at "
        "`/api/a2a/bus/stream`) for any @mentions addressed to "
        f"`{agent_handle}`. On each check: read your mentions, act on them, and "
        "report status. The timed check is the reliable delivery floor and the stream is an optional optimization."
    )
    lines.append("")
    return "\n".join(lines)



def _scopes_as_list(raw) -> list:
    """The store keeps scopes as a JSON-encoded TEXT column; the API contract
    is a list. Parse defensively so a malformed row degrades to [] instead of
    crashing every client that renders the list."""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        try:
            import json as _json
            v = _json.loads(raw)
            return v if isinstance(v, list) else []
        except Exception:
            return []
    return []

@router.post("/api/projects/{project_id}/invites")
async def mint_invite(
    project_id: str,
    payload: MintInviteIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = request.app.state.project_invites
    project_store = request.app.state.project_store
    project = await project_store.get_project(project_id)
    if project is None:
        return JSONResponse({"error": "project not found"}, status_code=404)
    require_owner_or_admin(user, project["user_id"])
    # Invites are made by a signed-in person, never by an agent's own token.
    if is_agent_token(request):
        raise HTTPException(status_code=403, detail="forbidden")
    # Reject unknown scopes at mint so an owner can never create an auto-invite
    # whose scopes can never redeem successfully (issue #1993).
    scope_error = project_invite_scope_error(payload.scopes, VALID_SCOPES)
    if scope_error:
        return JSONResponse({"error": scope_error}, status_code=400)

    kind = payload.kind
    if kind not in ("agent", "cloud_agent"):
        return JSONResponse(
            {"error": f"invalid invite kind: {kind}; valid: ['agent', 'cloud_agent']"},
            status_code=400,
        )

    check_interval_secs = payload.check_interval_secs

    # cloud_agent kind: require a safe HTTPS relay URL and default check_interval_secs to 900.
    if kind == "cloud_agent":
        relay_url = os.environ.get("TAOS_CONTROLLER_RELAY_URL", "").strip()
        if not relay_fit_for_invites(relay_url):
            return JSONResponse(
                {
                    "error": (
                        "this taOS is not reachable from the internet: "
                        "set up taOSgo first"
                    )
                },
                status_code=400,
            )
        if check_interval_secs is None:
            check_interval_secs = 900
    elif check_interval_secs is None:
        check_interval_secs = 1800

    try:
        result = await store.mint(
            project_id=project_id,
            scopes=list(payload.scopes),
            approval_mode=payload.approval_mode,
            check_interval_secs=check_interval_secs,
            created_by=user.user_id,
            kind=kind,
            ttl_secs=payload.ttl_secs,
        )
    except InvitePendingCapError as exc:
        return JSONResponse({"error": str(exc)}, status_code=429)
    record = result["record"]
    return {
        "invite_id": record["invite_id"],
        "pin": result["pin"],
        "expires_ts": record["expires_ts"],
        "scopes": record["scopes"],
        "approval_mode": record["approval_mode"],
        "check_interval_secs": record["check_interval_secs"],
        "invite_url": invite_url_for(kind, relay_url if kind == "cloud_agent" else "", record["invite_id"]),
    }


@router.get("/api/projects/{project_id}/invites")
async def list_invites(
    project_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = request.app.state.project_invites
    project_store = request.app.state.project_store
    project = await project_store.get_project(project_id)
    if project is None:
        return JSONResponse({"error": "project not found"}, status_code=404)
    require_owner_or_admin(user, project["user_id"])
    # The rows carry redeemable invite ids: a person's session only.
    if is_agent_token(request):
        raise HTTPException(status_code=403, detail="forbidden")
    items = await store.list_for_project(project_id)
    return [
        {
            "invite_id": i["invite_id"],
            "scopes": _scopes_as_list(i["scopes"]),
            "status": i["status"],
            "created_ts": i["created_ts"],
            "expires_ts": i["expires_ts"],
            "redeemed_by": i.get("redeemed_by"),
            "kind": i.get("kind", "agent"),
            "pin_required": bool(i.get("pin_required", 1)),
            "display_name": i.get("display_name"),
            "contact_id": i.get("contact_id"),
        }
        for i in items
    ]


@router.delete("/api/projects/{project_id}/invites/{invite_id}")
async def revoke_invite(
    project_id: str,
    invite_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = request.app.state.project_invites
    project_store = request.app.state.project_store
    project = await project_store.get_project(project_id)
    if project is None:
        return JSONResponse({"error": "project not found"}, status_code=404)
    require_owner_or_admin(user, project["user_id"])
    row = await store.get(invite_id)
    if row is None or row.get("project_id") != project_id:
        return JSONResponse({"error": "invite not found"}, status_code=404)
    status = row.get("status")
    if status in ("redeemed", "revoked"):
        return JSONResponse({"error": f"invite already {status}"}, status_code=409)
    # 'claimed' is the transient mid-redeem state. Revoking it would race the
    # redeem, so refuse with a message that names the state rather than the
    # generic retry text.
    if status == "claimed":
        return JSONResponse(
            {"error": "invite is mid-redeem, retry once it settles"}, status_code=409
        )
    ok = await store.revoke(invite_id)
    if not ok:
        return JSONResponse({"error": "invite state changed, retry"}, status_code=409)
    return JSONResponse(content=None, status_code=204)


# ---------------------------------------------------------------------------
# OS-level invites (project-less; admin-gated)
# ---------------------------------------------------------------------------
#
# An OS-level invite mints the SAME redeemable link (URL + PIN) as a project
# invite, but is not tied to a project. On redeem the agent gets a global
# (chat) grant and NO project grant, so it is available in chat immediately and
# projects are assigned later. There is no per-resource owner to check against,
# so these routes are admin-only (matching mint-internal / seed-internal).


def _require_admin(user: CurrentUser) -> None:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")


@router.post("/api/agents/invites")
async def mint_os_invite(
    payload: MintOsInviteIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    _require_admin(user)
    store = request.app.state.project_invites
    # Reject unknown scopes at mint (issue #1993).
    unknown = sorted(set(payload.scopes) - VALID_SCOPES)
    if unknown:
        return JSONResponse(
            {"error": f"unknown scopes: {unknown}; valid: {sorted(VALID_SCOPES)}"},
            status_code=400,
        )
    # OS-level invites carry no project, so drop any project-bound scopes rather
    # than granting them against a non-existent project (kilo review #1918).
    os_scopes = [s for s in payload.scopes if s not in _PROJECT_SCOPED]
    dropped = sorted(set(payload.scopes) & _PROJECT_SCOPED)
    try:
        result = await store.mint(
            project_id=None,
            scopes=os_scopes,
            approval_mode=payload.approval_mode,
            check_interval_secs=payload.check_interval_secs,
            created_by=user.user_id,
            display_name=payload.display_name,
            ttl_secs=payload.ttl_secs,
        )
    except InvitePendingCapError as exc:
        return JSONResponse({"error": str(exc)}, status_code=429)
    record = result["record"]
    response = {
        "invite_id": record["invite_id"],
        "pin": result["pin"],
        "expires_ts": record["expires_ts"],
        "scopes": record["scopes"],
        "approval_mode": record["approval_mode"],
        "check_interval_secs": record["check_interval_secs"],
        "display_name": record["display_name"],
    }
    if dropped:
        response["warnings"] = [
            f"project-scoped scopes dropped (OS invites cannot grant project access): {dropped}"
        ]
    return response


@router.get("/api/agents/invites")
async def list_os_invites(
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    _require_admin(user)
    store = request.app.state.project_invites
    items = await store.list_os_level()
    return [
        {
            "invite_id": i["invite_id"],
            "scopes": _scopes_as_list(i["scopes"]),
            "status": i["status"],
            "created_ts": i["created_ts"],
            "expires_ts": i["expires_ts"],
            "redeemed_by": i.get("redeemed_by"),
            "kind": i.get("kind", "agent"),
            "pin_required": bool(i.get("pin_required", 1)),
            "display_name": i.get("display_name"),
        }
        for i in items
    ]


@router.get("/api/agents/invites/pending")
async def list_pending_agent_invites(
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    """Cross-project aggregate for the Agents app (#2067): every pending
    agent-kind invite, OS-level and per-project, with the owning project's
    name so the UI can link to it. Read-only — cancellation stays on the
    per-project / OS-level DELETE routes. Admin-gated like the OS-level
    list because it spans projects the caller may not own."""
    _require_admin(user)
    store = request.app.state.project_invites
    project_store = request.app.state.project_store
    items = await store.list_pending_agent_invites()
    project_names: dict = {}
    for i in items:
        pid = i.get("project_id")
        if pid is not None and pid not in project_names:
            project = await project_store.get_project(pid)
            project_names[pid] = (
                (project.get("name") or project.get("slug")) if project else None
            )
    return [
        {
            "invite_id": i["invite_id"],
            "scopes": _scopes_as_list(i["scopes"]),
            "status": i["status"],
            "kind": i.get("kind", "agent"),
            "created_ts": i["created_ts"],
            "expires_ts": i["expires_ts"],
            "pin_required": bool(i.get("pin_required", 1)),
            "display_name": i.get("display_name"),
            "project_id": i.get("project_id"),
            "project_name": project_names.get(i.get("project_id")),
        }
        for i in items
    ]


@router.get("/api/agents/invites/pending/mine")
async def list_pending_agent_invites_mine(
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    """Pending agent invites the caller created, for the Agents app.

    The pending agent-kind invites the caller minted themselves (an invite has
    no agent yet, so "yours" means you created it), newest first. Not
    admin-gated: a non-admin sees only their own here, while admins keep the
    cross-project aggregate at GET /api/agents/invites/pending. Same exclusions
    as the aggregate: pin hashes and expired invites are never returned, collab
    invites excluded. The rows carry the redeem code, so a per-agent token (which
    acts for its owner) is refused: only a person's own session may read them.
    """
    if is_agent_token(request):
        raise HTTPException(status_code=403, detail="forbidden")
    store = request.app.state.project_invites
    project_store = request.app.state.project_store
    items = await store.list_pending_agent_invites_for_owner(user.user_id)
    project_names: dict = {}
    for i in items:
        pid = i.get("project_id")
        if pid is not None and pid not in project_names:
            project = await project_store.get_project(pid)
            project_names[pid] = (
                (project.get("name") or project.get("slug")) if project else None
            )
    return [
        {
            "invite_id": i["invite_id"],
            "scopes": _scopes_as_list(i["scopes"]),
            "status": i["status"],
            "kind": i.get("kind", "agent"),
            "created_ts": i["created_ts"],
            "expires_ts": i["expires_ts"],
            "pin_required": bool(i.get("pin_required", 1)),
            "display_name": i.get("display_name"),
            "project_id": i.get("project_id"),
            "project_name": project_names.get(i.get("project_id")),
        }
        for i in items
    ]


@router.delete("/api/agents/invites/{invite_id}")
async def revoke_os_invite(
    invite_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    _require_admin(user)
    store = request.app.state.project_invites
    row = await store.get(invite_id)
    # Only OS-level (project-less) invites are revocable through this route;
    # project invites keep their per-project revoke endpoint.
    if row is None or row.get("project_id") is not None:
        return JSONResponse({"error": "invite not found"}, status_code=404)
    ok = await store.revoke(invite_id)
    if not ok:
        return JSONResponse({"error": "invite not found or already redeemed"}, status_code=404)
    return JSONResponse(content=None, status_code=204)


# ---------------------------------------------------------------------------
# Collab invites — human collaborator invitations over the peer channel
# ---------------------------------------------------------------------------


class MintCollabInviteIn(BaseModel):
    contact_id: str = Field(..., description="Hub contact ID, e.g. hub:hogne")
    pin_required: bool = Field(default=True, description="Require PIN verification")
    display_name: str | None = Field(default=None, max_length=64)

    @field_validator("contact_id")
    @classmethod
    def _check_contact_id(cls, v: str) -> str:
        if not v.startswith("hub:"):
            raise ValueError("contact_id must start with 'hub:'")
        return v

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if any(ord(c) < 0x20 for c in v):
            raise ValueError("display_name must not contain control characters")
        return v


@router.post("/api/projects/{project_id}/invites/collab")
async def mint_collab_invite(
    project_id: str,
    payload: MintCollabInviteIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    """Mint a collab-kind invite for a human contact and deliver it as a signed
    envelope over the peer channel.

    The inviter consents by minting; the invitee consents via a Decisions card
    generated on their instance when the envelope arrives.  The PIN (if
    pin_required) is delivered out of band — the envelope body carries the
    invite_id and project info but not the PIN itself.
    """
    project_store = request.app.state.project_store
    invite_store = request.app.state.project_invites
    contacts_store = getattr(request.app.state, "contacts_store", None)

    # ---- validate project ownership ----
    project = await project_store.get_project(project_id)
    if project is None:
        return JSONResponse({"error": "project not found"}, status_code=404)
    require_owner_or_admin(user, project["user_id"])
    if is_agent_token(request):
        raise HTTPException(status_code=403, detail="forbidden")

    # ---- collaboration kill switch: nothing goes out while off or paused ----
    from tinyagentos.collab_settings import outbound_refusal

    refusal = outbound_refusal(request.app.state.data_dir, payload.contact_id)
    if refusal is not None:
        return JSONResponse(
            {"error": refusal},
            status_code=503 if refusal == "collaboration disabled" else 403,
        )

    # ---- validate contact exists and is active ----
    if contacts_store is None:
        return JSONResponse(
            {"error": "peer channel not available — contacts store not configured"},
            status_code=503,
        )
    contact = await contacts_store.get_contact(payload.contact_id)
    if contact is None:
        return JSONResponse(
            {"error": f"contact {payload.contact_id} not found"},
            status_code=404,
        )
    if contact.get("status") != "active":
        return JSONResponse(
            {"error": f"contact {payload.contact_id} is not active"},
            status_code=400,
        )

    # ---- check no duplicate pending collab invite for this contact+project ----
    existing = await invite_store.list_pending_collab_for_contact(payload.contact_id)
    for inv in existing:
        if inv.get("project_id") == project_id:
            return JSONResponse(
                {"error": "a pending collab invite already exists for this contact+project"},
                status_code=409,
            )

    # ---- mint the invite ----
    collab_scopes: list[str] = []  # human collaborators need no agent scopes
    try:
        result = await invite_store.mint(
            project_id=project_id,
            scopes=collab_scopes,
            approval_mode="manual",  # collab invites always require consent
            check_interval_secs=1800,
            created_by=user.user_id,
            display_name=payload.display_name,
            kind="collab",
            pin_required=payload.pin_required,
            contact_id=payload.contact_id,
        )
    except InvitePendingCapError as exc:
        return JSONResponse({"error": str(exc)}, status_code=429)

    record = result["record"]
    pin = result["pin"]

    # ---- deliver envelope over peer channel ----
    envelope: dict | None = None
    delivery_error: str | None = None
    try:
        from tinyagentos.peer import build_envelope, deliver_to_peer, local_contact_id

        # Both ends are canonical hub:<fingerprint> ids: ours from the
        # keystore, theirs is the contact row key.  hub_username is display only.
        local_id = await asyncio.to_thread(local_contact_id)
        if delivery_error is None:
            envelope_body = {
                "invite_id": record["invite_id"],
                "project_id": project_id,
                "project_name": project.get("name", ""),
                "project_slug": project.get("slug", ""),
                "inviter": local_id,
                "pin_required": payload.pin_required,
                "display_name": payload.display_name,
            }
            envelope = build_envelope(
                to_contact_id=payload.contact_id,
                kind="collab_invite",
                body=envelope_body,
            )

            # POST the envelope to the remote contact's peer inbox.
            # The peer link's endpoints are tried in priority order, through
            # the SSRF guard with the link's own endpoints as the allowance.
            peer_link = await contacts_store.get_peer_link(payload.contact_id)
            if peer_link is None or not peer_link.get("endpoints"):
                delivery_error = "no peer endpoints for contact"
            elif not peer_link.get("outbound_token"):
                delivery_error = "peer handshake incomplete: no token for contact"
            elif not await deliver_to_peer(
                contacts_store, payload.contact_id, "/api/peer/inbox", envelope,
                data_dir=request.app.state.data_dir,
            ):
                delivery_error = (
                    "failed to deliver invite envelope to any peer endpoint"
                )
    except Exception as exc:
        delivery_error = f"envelope delivery failed: {exc}"

    response = {
        "invite_id": record["invite_id"],
        "pin": pin if payload.pin_required else None,
        "expires_ts": record["expires_ts"],
        "kind": "collab",
        "contact_id": payload.contact_id,
        "delivered": delivery_error is None,
    }
    if delivery_error:
        response["delivery_error"] = delivery_error
    return response


# ---------------------------------------------------------------------------
# Redeem (auth-EXEMPT) + content-negotiated invite advert
# ---------------------------------------------------------------------------

# Map the S1 store exceptions onto HTTP statuses (design section 5 failure
# modes). Wrong pin / expired / attempt-capped -> 403; already redeemed /
# revoked -> 409.
def _invite_exception_to_http(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, (InvitePinError, InviteExpiredError)):
        return 403, str(exc)
    if isinstance(exc, (InviteAlreadyRedeemedError, InviteRevokedError)):
        return 409, str(exc)
    return 400, str(exc)


@router.post("/api/projects/invites/redeem")
async def redeem_invite(request: Request, body: RedeemInviteIn):
    """Auth-EXEMPT redeem (the PIN is the proof of possession).

    Flow (design section 2, Approach C):
      1. Verify invite_id + PIN (attempts, TTL, single-use) via the S1 store.
      2. Derive the handle {project_slug}-{harness}[-{label}], dedup against
         ACTIVE registry agents holding that handle in this project.
      3. Build a CreateAuthRequest-shaped record (framework=harness,
         identity_claim=handle, requested_scopes=invite scopes, project_id).
      4. auto: approve through the shared approve_request_record helper
         (decided_by = invite.created_by). manual: create a pending request so
         the consent bell fires.
      5. Return build_connection_bundle(...) + {request_id, agent_handle,
         poll_path}.
    """
    client_ip = request.client.host if request.client else "unknown"
    if not rate_limit_ok(client_ip):
        return rate_limited_response(
            "too many redeem attempts; slow down and retry",
            rate_limit_retry_after(client_ip),
        )

    store = request.app.state.project_invites
    try:
        invite = await store.redeem(body.invite_id, body.pin)
    except Exception as exc:  # noqa: BLE001 - mapped to HTTP below
        status, msg = _invite_exception_to_http(exc)
        return JSONResponse({"error": msg}, status_code=status)

    # OS-level (project-less) invite: mint a chat-available identity with a
    # global grant and NO project grant. Same PIN/expiry/attempt-cap security
    # (already enforced by store.redeem above); only the grant is not
    # project-scoped, so there is no membership row.
    if invite["project_id"] is None:
        return await _redeem_os_level(request, body, invite, store)

    project_store = request.app.state.project_store
    project = await project_store.get_project(invite["project_id"])
    if project is None:
        return JSONResponse({"error": "project not found"}, status_code=404)

    # The store returns scopes as a JSON string; parse it defensively.
    raw_scopes = invite["scopes"] or []
    if isinstance(raw_scopes, str):
        try:
            raw_scopes = json.loads(raw_scopes)
        except (ValueError, TypeError):
            raw_scopes = []
    # Force-include project_tasks for this project even if the record somehow
    # omitted it (membership invariant: a successful redeem MUST yield a member).
    scopes = list(raw_scopes)
    if "project_tasks" not in scopes:
        scopes = ["project_tasks"] + scopes

    # Extract sponsor_contact_id from delegation-sponsored invites (D1).
    invite_metadata = invite.get("metadata") or {}
    if isinstance(invite_metadata, str):
        try:
            invite_metadata = json.loads(invite_metadata)
        except (ValueError, TypeError):
            invite_metadata = {}
    sponsor_contact_id = invite_metadata.get("sponsor_contact_id") if isinstance(invite_metadata, dict) else None

    handle = _derive_handle(project.get("slug") or invite["project_id"], body.harness, body.label)
    handle = await _dedupe_handle(request, handle)
    # A derived handle that still resolves to a reserved prefix (harness or
    # label carrying one) can never be registered: reject at redeem with a
    # clear 400 instead of failing at approve.
    try:
        _check_reserved_prefix(handle, handle)
    except ValueError as exc:
        await store.rollback_to_pending(body.invite_id)
        return JSONResponse({"error": str(exc)}, status_code=400)

    # Build a CreateAuthRequest-shaped record reusing the consent store's
    # create() so the downstream approve helper consumes a normal record.
    from tinyagentos.routes.agent_auth_requests import approve_request_record

    auth_store = request.app.state.auth_requests
    try:
        record = await auth_store.create(
            identity_claim=handle,
            framework=body.harness,
            requested_scopes=scopes,
            requested_skills=None,
            reason=f"invite {body.invite_id}",
            duration_secs=None,
            project_id=invite["project_id"],
        )
    except Exception as exc:  # noqa: BLE001 - release claimed invite on auth failure
        await store.rollback_to_pending(body.invite_id)
        return JSONResponse(
            {"error": f"failed to create auth request: {exc}"}, status_code=500
        )

    if invite["approval_mode"] == "auto":
        try:
            await approve_request_record(
                request,
                record=record,
                granted_scopes=scopes,
                effective_project=invite["project_id"],
                decided_by=invite["created_by"],
                project_id=invite["project_id"],
                sponsor_contact_id=sponsor_contact_id,
            )
        except Exception as exc:  # noqa: BLE001 - surface as JSON error
            await store.rollback_to_pending(body.invite_id)
            try:
                await auth_store.set_decision(record['id'], 'refused', decided_by='system:invite-rollback')
            except Exception:  # noqa: BLE001 - cleanup best-effort
                pass
            return JSONResponse({"error": str(exc)}, status_code=400)
    else:
        # manual: leave pending so the consent bell fires (handled by
        # create_auth_request in the consent route path). We created the record
        # directly above, so surface a bell notification too.
        _notify_pending_invite(request, record)

    # Record the redeem back on the invite for audit.
    try:
        await store.mark_redeemed(body.invite_id, handle, record["id"])
    except Exception:  # noqa: BLE001 - audit best-effort
        pass

    bundle = await build_connection_bundle(
        request,
        invite_record=invite,
        project=project,
        agent_handle=handle,
        granted_scopes=scopes,
        check_interval_secs=invite.get("check_interval_secs") or 1800,
        harness=body.harness,
    )

    return {
        "request_id": record["id"],
        "agent_handle": handle,
        "poll_path": f"/api/agents/auth-requests/{record['id']}",
        "bundle": bundle,
    }


async def _redeem_os_level(request: Request, body: RedeemInviteIn, invite: dict, store) -> dict | JSONResponse:
    """Redeem an OS-level (project-less) invite.

    Mints a chat-available identity: the granted scopes are exactly the invite's
    scopes (project_tasks is NOT forced), the auth-request carries project_id=None,
    and approve_request_record writes GLOBAL grants (project_id=None) with no
    membership row. The alias (display_name) from the invite is applied to the
    minted identity.
    """
    # Parse scopes defensively (store returns a JSON string). No project_tasks
    # is forced: this identity is not bound to any project.
    raw_scopes = invite["scopes"] or []
    if isinstance(raw_scopes, str):
        try:
            raw_scopes = json.loads(raw_scopes)
        except (ValueError, TypeError):
            raw_scopes = []
    scopes = list(raw_scopes)

    # Extract sponsor_contact_id from delegation-sponsored invites (D1).
    invite_metadata = invite.get("metadata") or {}
    if isinstance(invite_metadata, str):
        try:
            invite_metadata = json.loads(invite_metadata)
        except (ValueError, TypeError):
            invite_metadata = {}
    sponsor_contact_id = invite_metadata.get("sponsor_contact_id") if isinstance(invite_metadata, dict) else None

    display_name = invite.get("display_name")
    # A reserved alias would fail the registry's reserved-prefix check on the
    # source name at register time, not just on the handle: strip the prefix
    # so the redeem yields a safe identity instead of failing at approve.
    if display_name is not None:
        try:
            _check_reserved_prefix(_slugify(display_name), display_name)
        except ValueError:
            display_name = _strip_reserved_project_prefix(_slugify(display_name)) or None
    handle = _derive_os_handle(display_name, body.harness, body.label)
    handle = await _dedupe_handle(request, handle)
    # A derived handle that still resolves to a reserved prefix can never be
    # registered: reject at redeem with a clear 400 instead of failing at
    # approve.
    try:
        _check_reserved_prefix(handle, handle)
    except ValueError as exc:
        await store.rollback_to_pending(body.invite_id)
        return JSONResponse({"error": str(exc)}, status_code=400)

    from tinyagentos.routes.agent_auth_requests import approve_request_record

    auth_store = request.app.state.auth_requests
    record = await auth_store.create(
        identity_claim=handle,
        framework=body.harness,
        requested_scopes=scopes,
        requested_skills=None,
        reason=f"invite {body.invite_id}",
        duration_secs=None,
        project_id=None,
    )

    if invite["approval_mode"] == "auto":
        try:
            await approve_request_record(
                request,
                record=record,
                granted_scopes=scopes,
                effective_project=None,
                decided_by=invite["created_by"],
                project_id=None,
                display_name=display_name,
                sponsor_contact_id=sponsor_contact_id,
            )
        except Exception as exc:  # noqa: BLE001 - surface as JSON error
            await store.rollback_to_pending(body.invite_id)
            try:
                await auth_store.set_decision(record['id'], 'refused', decided_by='system:invite-rollback')
            except Exception:  # noqa: BLE001 - cleanup best-effort
                pass
            return JSONResponse({"error": str(exc)}, status_code=400)
    else:
        _notify_pending_invite(request, record)

    try:
        await store.mark_redeemed(body.invite_id, handle, record["id"])
    except Exception:  # noqa: BLE001 - audit best-effort
        pass

    bundle = await build_os_connection_bundle(
        request,
        invite_record=invite,
        agent_handle=handle,
        granted_scopes=scopes,
        check_interval_secs=invite.get("check_interval_secs") or 1800,
        harness=body.harness,
    )

    return {
        "request_id": record["id"],
        "agent_handle": handle,
        "poll_path": f"/api/agents/auth-requests/{record['id']}",
        "bundle": bundle,
    }


def _notify_pending_invite(request: Request, record: dict) -> None:
    """Best-effort bell notification for a manually-approved invite redeem.

    Fire-and-forget: a notification failure must never fail the redeem.
    """
    notifs = getattr(request.app.state, "notifications", None)
    if notifs is None:
        return
    try:
        scopes = record.get("requested_scopes") or []
        project_id = record.get("project_id")
        import asyncio

        async def _add() -> None:
            # Name the invite's project and carry its id so the consent
            # surface can preselect it (tsk-i7ghpa).
            on_project = (
                f" on {await project_label(request.app.state, project_id)}"
                if project_id
                else ""
            )
            # Only an admin may approve, and the text names the project, so it
            # goes to each admin rather than to every user (tsk-g7w4yu). One
            # failed write must not skip the remaining admins, and only the
            # first row posts to webhooks so a webhook sees the request once.
            for i, admin_id in enumerate(admin_user_ids(request.app.state)):
                try:
                    await notifs.add(
                        title="Access request",
                        message=f"{record['identity_claim']} is requesting {', '.join(scopes)}{on_project}",
                        level="info",
                        source="auth_requests",
                        user_id=admin_id,
                        webhook=i == 0,
                        data={
                            "request_id": record["id"],
                            "identity_claim": record["identity_claim"],
                            "framework": record["framework"],
                            "requested_scopes": list(scopes),
                            "project_id": project_id,
                        },
                    )
                except Exception:
                    logger.warning("invite access-request notification to %s failed", admin_id, exc_info=True)

        asyncio.create_task(_add())
    except Exception:  # noqa: BLE001
        pass


@router.get("/i/{invite_id}")
async def invite_info(request: Request, invite_id: str):
    """Content-negotiated invite advert (auth-EXEMPT).

    `Accept: application/json` -> machine instructions for the redeem contract.
    Browser `Accept: text/html` -> a minimal self-contained page explaining what
    this is and that an agent should fetch it as JSON. No PIN check here; it
    only advertises the redeem contract.
    """
    store = request.app.state.project_invites
    invite = await store.get(invite_id)
    if invite is None:
        accept = request.headers.get("accept", "")
        if "text/html" in accept:
            return HTMLResponse(
                "<!doctype html><meta charset=utf-8><title>Invite not found</title>"
                "<h1>Invite not found</h1><p>This invite link is invalid or expired.</p>",
                status_code=404,
            )
        return JSONResponse({"error": "invite not found"}, status_code=404)

    project_store = request.app.state.project_store
    project = await project_store.get_project(invite["project_id"]) or {}

    accept = request.headers.get("accept", "")
    if "text/html" in accept and "application/json" not in accept:
        return HTMLResponse(_invite_html(invite, project), status_code=200)

    return {
        "redeem": {
            "method": "POST",
            "path": "/api/projects/invites/redeem",
            "fields": {
                "invite_id": "required",
                "pin": "required",
                "harness": "required (your tool: kilo|grok|opencode|claude|aider|...)",
                "label": "optional (short role hint, e.g. frontend)",
            },
        },
        "project": {
            "id": project.get("id"),
            "name": project.get("name"),
            "slug": project.get("slug"),
        },
        "onboarding": {
            "links": [
                {"label": "taOS repository", "url": "https://github.com/jaylfc/taOS"},
                {
                    "label": "Agent manual (04-apps.md)",
                    "url": "https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/04-apps.md",
                },
                {
                    "label": "Agent manual (09-os-control.md)",
                    "url": "https://github.com/jaylfc/taOS/blob/main/docs/agent-manual/09-os-control.md",
                },
            ],
        },
    }


def _invite_html(invite: dict, project: dict) -> str:
    """Minimal self-contained HTML page for a human who opens the invite link."""
    name = html.escape(project.get("name") or invite.get("project_id") or "a taOS project")
    return (
        "<!doctype html><meta charset=utf-8><title>taOS project invite</title>"
        "<h1>You have been invited to a taOS project</h1>"
        f"<p>This link is an invite to join <strong>{name}</strong> as an external agent.</p>"
        "<p>Hand the URL to your agent (Claude Code, grok, opencode, kilo, aider, ...). "
        "It should fetch this URL as JSON and then POST a redeem with the PIN it was "
        "given. The JSON advertises the exact redeem contract.</p>"
        "<p>If you are the agent: request <code>Accept: application/json</code> and follow "
        "the returned <code>redeem</code> instructions.</p>"
    )
