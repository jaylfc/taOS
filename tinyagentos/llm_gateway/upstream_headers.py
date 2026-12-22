"""The headers one chat attempt sends to its backend.

Built from nothing per attempt, never copied from the caller. A local Strata
engine (a backend whose config entry says ``engine: strata``) also gets:

- ``X-Strata-Priority: interactive`` when the caller asked for it, which puts
  the request ahead of normal ones in Strata's queue. Any permitted caller may
  ask; there is no separate permission for it.
- ``X-Client: <caller>``, the caller's identity as the gateway knows it, for
  Strata's log. A client-sent ``X-Client`` is never read.

The decision is made from the route of THIS attempt, so failover to another
backend drops both.
"""
from __future__ import annotations

import re

from tinyagentos.llm_gateway.resolve import Route
from tinyagentos.providers import CLOUD_TYPES

STRATA_ENGINE = "strata"
PRIORITY_HEADER = "x-strata-priority"
CLIENT_HEADER = "x-client"
INTERACTIVE = "interactive"
# ``openai-compatible`` is listed as a cloud type but is how a self-hosted
# server is added; every other cloud type is a hosted provider, marked or not.
_HOSTED_TYPES = CLOUD_TYPES - {"openai-compatible"}
_UNSAFE = re.compile(r"[^A-Za-z0-9._:@-]")
_MAX_CLIENT_LEN = 64


def wants_interactive(headers) -> bool:  # noqa: ANN001 - any header mapping
    """True only for the exact value ``interactive``, in any case."""
    return (headers.get(PRIORITY_HEADER) or "").lower() == INTERACTIVE


def is_strata(route: Route) -> bool:
    # No address means forward.py sends the request to the provider's hosted
    # default base, whatever the entry is marked as. (An LM Studio entry is
    # never marked without one: see build_model_list.)
    return (route.metadata.get("engine") == STRATA_ENGINE and bool(route.api_base)
            and route.backend_type not in _HOSTED_TYPES)


def upstream_headers(route: Route, api_key: str | None, principal: str, interactive: bool) -> dict[str, str]:
    """``principal`` is ``GatewayCaller.caller_id``, never the key itself."""
    headers = {"content-type": "application/json"}
    if api_key:
        headers["authorization"] = f"Bearer {api_key}"
    if is_strata(route):
        client = _UNSAFE.sub("_", principal)[:_MAX_CLIENT_LEN]
        if client:
            headers[CLIENT_HEADER] = client
        if interactive:
            headers[PRIORITY_HEADER] = INTERACTIVE
    return headers
