"""Route matchers for agent registry tokens, kept out of auth_middleware.

A route listed here accepts an agent's registry JWT in place of the admin
session. The route itself verifies the token, its grant and whose thing it is.
"""
from __future__ import annotations

import re

# Render jobs (scope gpu_render): submit, read the record and frames, cancel.
# An agent sees only its own renders.
_AGENT_RENDER_ROUTES = (
    ("POST", re.compile(r"^/api/gpu/render-jobs$")),
    ("GET", re.compile(r"^/api/gpu-queue/jobs/[^/]+$")),
    ("GET", re.compile(r"^/api/gpu-queue/jobs/[^/]+/artifacts/[^/]+$")),
    ("DELETE", re.compile(r"^/api/gpu/jobs/[^/]+$")),
)
# Agent self-serve quota lookup.
_AGENT_CONTAINER_QUOTA_ROUTE = ("GET", re.compile(r"^/api/agents/containers/quota$"))


# Shared folders: the route treats the token as that agent and asks the folder's
# member list. No scope is needed; membership is the grant.
_AGENT_SHARED_FOLDER_ROUTE = re.compile(r"^/api/shared-folders(/.*)?$")


def _is_agent_shared_folder_path(path: str) -> bool:
    """True for the shared folder routes, whatever the method."""
    return bool(_AGENT_SHARED_FOLDER_ROUTE.match(path))


def _is_agent_render_path(method: str, path: str) -> bool:
    """True only for the render job routes a gpu_render token may reach."""
    return any(m == method and rx.match(path) for m, rx in _AGENT_RENDER_ROUTES)


def _is_agent_container_quota_path(method: str, path: str) -> bool:
    """True only for GET /api/agents/containers/quota."""
    m, rx = _AGENT_CONTAINER_QUOTA_ROUTE
    return m == method and rx.match(path)
