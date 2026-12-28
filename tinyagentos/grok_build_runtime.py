"""Grok Build as the system taOS Agent's harness (operator override only).

One headless ``grok`` process per turn (the shared driver in
``tinyagentos/scripts/grok_build_bridge/grok_cli.py``), signed in with the
``xai_api_key`` secret from the device Secrets store, passed to the child
only as ``XAI_API_KEY``; taOS never writes it to disk or logs it. Mirrors
:mod:`tinyagentos.kilo_runtime`. ``auto`` never picks this harness.

The harness HOME is its own directory under data_dir, so the controller
user's own ``~/.grok`` login is never used; the workspace is a git repo so
grok's project discovery stops there. The conversation continues with
``--resume <session id>`` taken from the previous successful turn.

Confinement (grok runs here as the controller user, next to the Secrets
store): the harness NEVER passes ``--always-approve``. It runs with
:data:`CONTROLLER_PERMISSIONS`: ``--permission-mode default`` (only
read-only tools run unasked; headless grok refuses every other call), a
``--tools`` allowlist of the three read-only file tools (no shell, no edits,
no web, no MCP), ``--sandbox strict`` (reads confined to the workspace,
system paths and the harness's own ``~/.grok``; no child network), plus
``--disable-web-search`` and ``--no-subagents``. grok enforces the strict
profile with bubblewrap and refuses to start without it, so the harness is
not offered at all when ``bwrap`` is missing
(:class:`GrokSandboxUnavailableError`).

The taOS Agent model setting is shared by every harness, so it is passed to
grok only when it names a grok model (``grok-*``); otherwise grok runs the
account's default model.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from tinyagentos.kilo_runtime import TurnResult

__all__ = [
    "XAI_API_KEY_SECRET", "GrokBinaryNotFoundError", "GrokKeyMissingError", "GrokBuildHarness",
    "ensure_taos_grok_build_harness", "grok_key_present", "home_for", "model_flag_for",
    "resolve_grok_binary",
]

logger = logging.getLogger(__name__)

XAI_API_KEY_SECRET = "xai_api_key"
HOME_DIRNAME = "taos-agent-grok-build"
TURN_TIMEOUT = 300.0
_GROK_FALLBACK_PATHS = ("/usr/local/bin/grok", "~/.grok/bin/grok")

#: Never --always-approve on the controller host (see the module docstring).
CONTROLLER_PERMISSIONS: tuple[str, ...] = (
    "--permission-mode", "default",
    "--tools", "read_file,grep,list_dir",
    "--sandbox", "strict",
    "--disable-web-search", "--no-subagents",
)


class GrokBinaryNotFoundError(RuntimeError):
    """The ``grok`` binary is not installed or not reachable."""


class GrokKeyMissingError(RuntimeError):
    """The ``xai_api_key`` secret is absent or empty."""


class GrokSandboxUnavailableError(RuntimeError):
    """bubblewrap is missing, so grok's strict sandbox cannot be enforced."""


def resolve_bwrap() -> str | None:
    return shutil.which("bwrap")


def _grok_cli():
    """The shared turn driver, imported on first use so controller start-up
    never depends on the container-side scripts directory."""
    from tinyagentos.scripts.grok_build_bridge import grok_cli

    return grok_cli


def resolve_grok_binary() -> str | None:
    """``grok`` on PATH, then ``/usr/local/bin/grok``, then ``~/.grok/bin/grok``."""
    found = shutil.which("grok")
    if found:
        return found
    for candidate in _GROK_FALLBACK_PATHS:
        path = Path(candidate).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def model_flag_for(model: str | None) -> str | None:
    return model if model and model.startswith("grok-") else None


async def grok_key_present(app_state) -> bool:
    """Whether the Secrets store holds the xai_api_key secret (presence only)."""
    store = getattr(app_state, "secrets", None)
    if store is None:
        return False
    try:
        row = await store.get(XAI_API_KEY_SECRET, source="grok-build")
    except Exception:  # noqa: BLE001 - a broken store means no key
        logger.warning("grok_build_runtime: could not read the secrets store")
        return False
    return bool(row and row.get("value"))


def home_for(data_dir: str | Path) -> Path:
    return Path(data_dir) / HOME_DIRNAME


@dataclass
class GrokBuildHarness:
    """One grok home (with a git workspace) plus the API key it holds."""

    home: Path
    key: str = field(repr=False)
    model: str = ""
    binary: str = "grok"
    turn_timeout: float = TURN_TIMEOUT

    @property
    def workspace(self) -> Path:
        return self.home / "workspace"

    def write_home(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        os.chmod(self.home, 0o700)
        self.workspace.mkdir(parents=True, exist_ok=True)
        if not (self.workspace / ".git").exists():
            subprocess.run(["git", "init"], cwd=self.workspace, check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    async def run_turn(self, text: str, session_id: str | None = None,
                       on_event: Callable[[dict], None] | None = None) -> TurnResult:
        """One grok turn. Never raises for a failed turn (a missing binary
        raises :class:`GrokBinaryNotFoundError`). ``on_event`` is accepted for
        interface parity; the JSON output format has no events to stream."""
        grok_cli = _grok_cli()
        try:
            reply = await grok_cli.run_turn(
                self.binary, text, workspace=str(self.workspace), home=str(self.home),
                key=self.key, session_id=session_id, model=model_flag_for(self.model),
                timeout=self.turn_timeout, permissions=CONTROLLER_PERMISSIONS,
            )
        except grok_cli.GrokBinaryNotFoundError as exc:
            raise GrokBinaryNotFoundError(str(exc)) from exc
        # An error result can carry exit status 0 (is_error in the JSON): not a success.
        rc = reply.returncode if reply.ok else (reply.returncode or 1)
        return TurnResult(returncode=rc, reply=reply.text if reply.ok else "",
                          detail="" if reply.ok else reply.error, timed_out=reply.timed_out,
                          session_id=reply.session_id)


async def ensure_taos_grok_build_harness(app_state, model: str, system_prompt: str | None) -> GrokBuildHarness:
    """The Grok Build harness for ``model``; cached on
    ``app_state.taos_grok_build_harness`` and rebuilt when the model, binary
    or key changes. Raises :class:`GrokBinaryNotFoundError` without ``grok``
    and :class:`GrokKeyMissingError` without the secret. ``system_prompt`` is
    prefixed to the first user turn by the adapter, as for kilo."""
    binary = resolve_grok_binary()
    if binary is None:
        raise GrokBinaryNotFoundError("grok binary not found")
    if resolve_bwrap() is None:
        raise GrokSandboxUnavailableError("bwrap not found")
    store = getattr(app_state, "secrets", None)
    row = await store.get(XAI_API_KEY_SECRET, source="grok-build") if store is not None else None
    key = (row or {}).get("value") or ""
    if not key:
        raise GrokKeyMissingError(XAI_API_KEY_SECRET)
    model = model or ""
    harness = getattr(app_state, "taos_grok_build_harness", None)
    if harness is not None and (harness.key, harness.binary, harness.model) == (key, binary, model):
        return harness
    harness = GrokBuildHarness(home=home_for(app_state.data_dir), key=key, model=model, binary=binary)
    await asyncio.to_thread(harness.write_home)  # file I/O + git init
    app_state.taos_grok_build_harness = harness
    return harness
