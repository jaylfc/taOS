"""Coding sessions router group: one mount in routes/__init__.py for the
family, moved out of it to keep that file within its size baseline. The order
is the order they are matched in."""
from __future__ import annotations

from fastapi import APIRouter

from tinyagentos.routes import (
    ai_limits,
    coding_agent_links,
    coding_collector_requests,
    coding_collector_workers,
    coding_collectors,
    coding_pages,
    coding_sessions,
    device_coding_sessions,
)

router = APIRouter()

for _module in (
    coding_sessions,
    coding_collectors,
    ai_limits,
    coding_agent_links,
    coding_collector_requests,
    coding_collector_workers,
    device_coding_sessions,
    coding_pages,
):
    router.include_router(_module.router)
