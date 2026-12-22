"""Readiness checks for the taOS Agent harnesses that need a secret.

Kept out of :mod:`tinyagentos.routes.taos_agent` (at its size budget): each
helper returns ``(value, problem)`` where ``problem`` is the 503 response the
chat route sends back as is, or None when the harness is ready.
"""
from __future__ import annotations

import logging

from fastapi.responses import JSONResponse

from tinyagentos.adapters.grok_build_cli_adapter import GrokBuildCliAdapter, GrokBuildCliConfig
from tinyagentos.grok_build_runtime import (
    GrokBinaryNotFoundError,
    GrokKeyMissingError,
    GrokSandboxUnavailableError,
    ensure_taos_grok_build_harness,
)
from tinyagentos.hermes_runtime import HERMES_API_KEY_SECRET

logger = logging.getLogger("tinyagentos.routes.taos_agent")

_HERMES_NOT_READY = (
    "Hermes is not ready: add a hermes_api_key secret (the api_server's "
    "API_SERVER_KEY) in Secrets, or switch the taOS Agent to opencode."
)


async def hermes_key_or_problem(app_state) -> tuple[str, JSONResponse | None]:
    """Read the hermes_api_key secret (same lookup hermes_key_present uses)."""
    store = getattr(app_state, "secrets", None)
    if store is None:
        return "", JSONResponse({"error": _HERMES_NOT_READY}, status_code=503)
    try:
        row = await store.get(HERMES_API_KEY_SECRET, source="hermes")
    except Exception:
        logger.warning("taos-agent: could not read the secrets store")
        return "", JSONResponse({"error": _HERMES_NOT_READY}, status_code=503)
    key = (row or {}).get("value") or ""
    if not key:
        return "", JSONResponse({"error": _HERMES_NOT_READY}, status_code=503)
    return key, None


_GROK_NO_BINARY = ("Grok Build is not ready: make sure the grok binary is installed, "
                   "or switch the taOS Agent to opencode.")
_GROK_NO_SANDBOX = ("Grok Build is not ready: the controller runs grok inside its strict "
                    "sandbox, which needs bubblewrap (install the bubblewrap package), "
                    "or switch the taOS Agent to opencode.")
_GROK_NO_KEY = ("Grok Build is not ready: add an xai_api_key secret (an xAI API key) in "
                "Secrets, or switch the taOS Agent to opencode.")


async def grok_build_harness_or_problem(app_state, model: str, system_prompt: str | None):
    """(harness, None) when the Grok Build harness is ready, else (None, 503)."""
    try:
        return await ensure_taos_grok_build_harness(app_state, model, system_prompt), None
    except GrokBinaryNotFoundError:
        logger.error("taos-agent: grok binary not found")
        return None, JSONResponse({"error": _GROK_NO_BINARY}, status_code=503)
    except GrokSandboxUnavailableError:
        logger.error("taos-agent: bubblewrap missing, grok sandbox unavailable")
        return None, JSONResponse({"error": _GROK_NO_SANDBOX}, status_code=503)
    except GrokKeyMissingError:
        logger.error("taos-agent: xai_api_key secret missing")
        return None, JSONResponse({"error": _GROK_NO_KEY}, status_code=503)
    except Exception as exc:
        logger.exception("taos-agent: grok-build could not be provisioned")
        return None, JSONResponse(
            {"error": f"taOS agent runtime (grok-build) failed to start: {type(exc).__name__}"},
            status_code=503,
        )


def grok_build_adapter(app_state, harness, system_prompt: str | None, sink) -> GrokBuildCliAdapter:
    """The adapter, resuming the saved session only if the system prompt is unchanged."""
    adapter = GrokBuildCliAdapter(GrokBuildCliConfig(harness=harness, system=system_prompt), sink)
    if getattr(app_state, "taos_grok_build_session_prompt", None) == system_prompt:
        adapter.session_id = getattr(app_state, "taos_grok_build_session_id", None)
    return adapter


def save_grok_build_session(app_state, adapter, system_prompt: str | None) -> None:
    """Store the session, or clear it after a failed turn (None)."""
    app_state.taos_grok_build_session_id = adapter.session_id
    app_state.taos_grok_build_session_prompt = system_prompt
