"""Keep every deployed agent's registry token alive.

Deployed agents hold a 30-day registry token (``AGENT_TOKEN_TTL_SECONDS``).
Two things renew it:

1. The agent's own renewer (``scripts/agent_token_renewer.py``, running in the
   container) refreshes at half life through
   ``POST /api/agents/registry/refresh-token`` and replaces the token FILE
   atomically.  Nothing restarts.
2. This module is the controller's backstop.  At controller start and then
   daily it looks at every deployed agent that is active in the registry and
   re-issues a token to the ones whose token is near expiry, lapsed, of unknown
   age, or that have no renewer yet (agents deployed before renewal existed),
   handing it over the way deploy does (into the container) plus the renewer.

A revoke is never undone here.  Only an identity that is ``active`` in the
registry is touched, the status is read again just before minting and again
before the hand-over, nothing here calls register/activate/set_status or moves
``token_min_iat``, and the new token is minted at ``max(now, token_min_iat)``
so it is never older than a cutoff.  A token minted for an identity revoked a
moment later is inert anyway: every agent route checks the registry status.
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from tinyagentos.agent_registry_store import AGENT_TOKEN_TTL_SECONDS, mint_registry_token
from tinyagentos.scripts.agent_token_renewer import decode_claims, issue_and_expiry

logger = logging.getLogger(__name__)

TOKEN_DIR = "/root/.taos"
TOKEN_FILE = f"{TOKEN_DIR}/agent_token"
RENEWER_SCRIPT_REMOTE = f"{TOKEN_DIR}/agent_token_renewer.py"
RENEWER_UNIT_NAME = "taos-agent-token-renewer.service"
_RENEWER_SCRIPT_LOCAL = Path(__file__).parent / "scripts" / "agent_token_renewer.py"

# The agent renews at half life (15 days left).  The controller acts later, so it
# is a backstop for an agent whose renewer is gone or cannot reach us.
REISSUE_WITHIN_SECONDS = AGENT_TOKEN_TTL_SECONDS // 3
# What the UI and API call "lapsing".
LAPSING_WITHIN_SECONDS = 7 * 24 * 3600
PASS_INTERVAL_SECONDS = 24 * 3600
DEFAULT_BRIDGE_URL = "http://127.0.0.1:6969"

_ELIGIBLE_CONFIG_STATUSES = {"running"}


# ---------------------------------------------------------------------------
# Expiry arithmetic
# ---------------------------------------------------------------------------

def token_expiry(token: str) -> Optional[int]:
    """Expiry of *token* (unverified read), a no-exp token counting as expiring a
    lifetime after issue.  None when the token cannot be read at all."""
    try:
        return int(issue_and_expiry(decode_claims(token))[1])
    except (ValueError, TypeError):
        return None


def token_state_label(expires_at: Optional[int], now: float) -> str:
    """ok | lapsing (within 7 days) | lapsed | unknown.  Unknown is never "ok"."""
    if not expires_at:
        return "unknown"
    if expires_at <= now:
        return "lapsed"
    if expires_at - now <= LAPSING_WITHIN_SECONDS:
        return "lapsing"
    return "ok"


# ---------------------------------------------------------------------------
# Handing a token to a container
# ---------------------------------------------------------------------------

def _unit(bridge_url: str) -> str:
    return (
        "[Unit]\nDescription=taOS agent token renewer\nAfter=network.target\n\n"
        "[Service]\nType=simple\n"
        f"ExecStart=/usr/bin/env python3 {RENEWER_SCRIPT_REMOTE}\n"
        "Restart=always\nRestartSec=30\n"
        f"Environment=TAOS_BRIDGE_URL={bridge_url}\n"
        f"Environment=TAOS_AGENT_TOKEN_FILE={TOKEN_FILE}\n\n"
        "[Install]\nWantedBy=multi-user.target\n"
    )


class IncusOps:
    """Container operations for the pass.  Replaceable in tests."""

    @staticmethod
    def target(agent: dict) -> str:
        name = f"taos-agent-{agent['name']}"
        return f"{agent['remote']}:{name}" if agent.get("remote") else name

    async def _proj(self, agent: dict) -> list[str]:
        from tinyagentos import containers as c

        pinned = agent.get("incus_project")
        if pinned:
            return ["--project", pinned]
        if agent.get("remote"):
            return []
        return await c._project_args(self.target(agent))

    async def _exec(self, agent: dict, cmd: list[str], timeout: int = 60) -> tuple[int, str]:
        from tinyagentos import containers as c

        proj = await self._proj(agent)
        return await c._run(["incus", "exec", *proj, self.target(agent), "--", *cmd], timeout=timeout)

    async def read_token(self, agent: dict) -> Optional[str]:
        """The token the agent holds: its token file, else the env it was created with."""
        from tinyagentos import containers as c

        rc, out = await self._exec(agent, ["cat", TOKEN_FILE])
        if rc == 0 and out.strip():
            return out.strip()
        proj = await self._proj(agent)
        rc, out = await c._run(
            ["incus", "config", "get", *proj, self.target(agent), "environment.TAOS_AGENT_TOKEN"]
        )
        return out.strip() if rc == 0 and out.strip() else None

    async def bridge_url(self, agent: dict) -> str:
        from tinyagentos import containers as c

        proj = await self._proj(agent)
        rc, out = await c._run(
            ["incus", "config", "get", *proj, self.target(agent), "environment.TAOS_BRIDGE_URL"]
        )
        return out.strip() if rc == 0 and out.strip() else DEFAULT_BRIDGE_URL

    async def renewer_installed(self, agent: dict) -> bool:
        rc, _ = await self._exec(
            agent, ["sh", "-c", f"test -f {RENEWER_SCRIPT_REMOTE} && test -f {TOKEN_FILE}"]
        )
        return rc == 0

    async def hand_over(self, agent: dict, token: str, bridge_url: str) -> None:
        """Put *token* in the container's token file (atomic rename, 0600) and make
        sure the renewer is installed and running.  Raises RuntimeError on failure.

        The token travels in a 0600 temp file on the controller, never on a
        command line.
        """
        await hand_over_to_container(
            self.target(agent), await self._proj(agent), token, bridge_url
        )


async def hand_over_to_container(
    target: str, proj: list[str], token: str, bridge_url: str
) -> None:
    from tinyagentos import containers as c

    async def run(*cmd: str) -> tuple[int, str]:
        return await c._run(list(cmd), timeout=60)

    def must(rc_out: tuple[int, str], what: str) -> None:
        if rc_out[0] != 0:
            raise RuntimeError(f"{what} failed (rc={rc_out[0]}): {rc_out[1][-200:]}")

    ex = ["incus", "exec", *proj, target, "--"]
    must(await run(*ex, "mkdir", "-p", TOKEN_DIR), "create token dir")
    must(await run(*ex, "chmod", "700", TOKEN_DIR), "protect token dir")

    fd, tmp = tempfile.mkstemp(prefix="taos-tok-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
        must(
            await run("incus", "file", "push", *proj, "--mode", "0600", tmp, f"{target}{TOKEN_FILE}.new"),
            "push token",
        )
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    # Same directory, so the rename is atomic: readers see the old or the new file.
    must(await run(*ex, "mv", "-f", f"{TOKEN_FILE}.new", TOKEN_FILE), "swap token file")

    if not _RENEWER_SCRIPT_LOCAL.exists():
        raise RuntimeError(f"renewer script missing at {_RENEWER_SCRIPT_LOCAL}")
    must(
        await run("incus", "file", "push", *proj, "--mode", "0755",
                  str(_RENEWER_SCRIPT_LOCAL), f"{target}{RENEWER_SCRIPT_REMOTE}"),
        "push renewer",
    )
    has_systemd = await run(*ex, "sh", "-c", "command -v systemctl >/dev/null 2>&1 && echo yes || echo no")
    if has_systemd[0] == 0 and has_systemd[1].strip() == "yes":
        ufd, upath = tempfile.mkstemp(suffix=".service")
        try:
            with os.fdopen(ufd, "w", encoding="utf-8") as fh:
                fh.write(_unit(bridge_url))
            must(
                await run("incus", "file", "push", *proj, upath,
                          f"{target}/etc/systemd/system/{RENEWER_UNIT_NAME}"),
                "push renewer unit",
            )
        finally:
            try:
                os.unlink(upath)
            except OSError:
                pass
        await run(*ex, "systemctl", "daemon-reload")
        # enable --now starts it if stopped; a running renewer re-reads the file each pass
        must(await run(*ex, "systemctl", "enable", "--now", RENEWER_UNIT_NAME), "start renewer")
    else:
        must(
            await run(
                *ex, "sh", "-c",
                f"TAOS_BRIDGE_URL='{bridge_url}' TAOS_AGENT_TOKEN_FILE={TOKEN_FILE} "
                f"nohup python3 {RENEWER_SCRIPT_REMOTE} > {TOKEN_DIR}/token_renewer.log 2>&1 &",
            ),
            "start renewer (nohup)",
        )


# ---------------------------------------------------------------------------
# The pass
# ---------------------------------------------------------------------------

def _owner_deployed(record: dict) -> bool:
    return (
        record.get("status") == "active"
        and bool(record.get("user_id"))
        and record.get("origin", "taos-deployed") == "taos-deployed"
    )


async def run_reissue_pass(
    *,
    registry: Any,
    agents: list[dict],
    signing_key_pem: bytes,
    ops: Any = None,
    now: Optional[float] = None,
) -> dict:
    """One pass.  Returns counts: reissued, ok, skipped, failed.  Never raises per agent."""
    ops = ops or IncusOps()
    now = time.time() if now is None else now
    out = {"reissued": 0, "ok": 0, "skipped": 0, "failed": 0}
    state = await registry.list_token_state()
    for agent in agents:
        cid = agent.get("registry_canonical_id") or ""
        if not cid or agent.get("status") not in _ELIGIBLE_CONFIG_STATUSES:
            out["skipped"] += 1
            continue
        try:
            record = await registry.get(cid)
            if record is None or not _owner_deployed(record):
                out["skipped"] += 1
                continue
            known = int((state.get(cid) or {}).get("expires_at") or 0)
            if not known:
                held = await ops.read_token(agent)
                known = (token_expiry(held) if held else None) or 0
            installed = await ops.renewer_installed(agent)
            if known and known - now > REISSUE_WITHIN_SECONDS and installed:
                if not (state.get(cid) or {}).get("expires_at"):
                    await registry.record_token_issue(cid, known, "seen", issued_at=int(now))
                out["ok"] += 1
                continue
            # Re-read the registry right before minting: a revoke that landed
            # during the probes above must win.
            record = await registry.get(cid)
            if record is None or not _owner_deployed(record):
                out["skipped"] += 1
                continue
            token = mint_registry_token(
                cid,
                signing_key_pem,
                user_id=record.get("user_id", ""),
                framework=record.get("framework", ""),
                iat=max(int(now), int(record.get("token_min_iat") or 0)),
            )
            new_exp = token_expiry(token) or 0
            bridge = await ops.bridge_url(agent)
            record = await registry.get(cid)
            if record is None or not _owner_deployed(record):
                out["skipped"] += 1
                continue
            await ops.hand_over(agent, token, bridge)
            await registry.record_token_issue(cid, new_exp, "controller", issued_at=int(now))
            out["reissued"] += 1
            logger.info("agent token re-issued for %s", cid)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one agent never stops the pass
            out["failed"] += 1
            logger.warning("agent token re-issue failed for %s: %s", cid, exc)
            try:
                await registry.record_token_error(cid, str(exc))
            except Exception:  # noqa: BLE001
                pass
    return out


async def run_reissue_loop(
    *,
    registry: Any,
    get_agents,
    signing_key_pem: bytes,
    ops: Any = None,
    interval: float = PASS_INTERVAL_SECONDS,
    first_delay: float = 30.0,
) -> None:
    """Supervised background task: a pass shortly after start, then daily.  Never fatal."""
    await asyncio.sleep(first_delay)
    while True:
        try:
            result = await run_reissue_pass(
                registry=registry, agents=list(get_agents() or []),
                signing_key_pem=signing_key_pem, ops=ops,
            )
            if result["reissued"] or result["failed"]:
                logger.info("agent token pass: %s", result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("agent token pass failed (%s); retrying next interval", type(exc).__name__)
        await asyncio.sleep(interval)


# ---------------------------------------------------------------------------
# Reporting (API, CLI, UI)
# ---------------------------------------------------------------------------

async def token_health(registry: Any, records: list[dict], now: Optional[float] = None) -> list[dict]:
    """One row per active agent identity: when its token lapses and in what state."""
    now = time.time() if now is None else now
    state = await registry.list_token_state()
    rows = []
    for rec in records:
        if rec.get("status") != "active" or rec.get("origin", "taos-deployed") != "taos-deployed":
            continue
        s = state.get(rec["canonical_id"]) or {}
        exp = int(s.get("expires_at") or 0) or None
        rows.append({
            "canonical_id": rec["canonical_id"],
            "display_name": rec.get("display_name", ""),
            "token_expires_at": exp,
            "token_seconds_left": int(exp - now) if exp else None,
            "token_state": token_state_label(exp, now),
            "token_issued_by": s.get("issued_by") or None,
            "token_last_error": s.get("last_error") or None,
        })
    return rows
