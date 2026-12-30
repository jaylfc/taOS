"""The controller starts every start-up reconciler from one module."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tinyagentos.startup_reconcilers import start_startup_reconcilers

_TARGETS = (
    "tinyagentos.llm_gateway.cutover.run_startup_reconcile",
    "tinyagentos.agent_controller_listener.run_startup_reconcile",
    "tinyagentos.qmd_service.run_qmd_service_check",
    "tinyagentos.installers.exposure_migration.run_port_exposure_migration",
)


@pytest.mark.asyncio
async def test_every_reconciler_runs_as_a_supervised_task():
    state = SimpleNamespace(_background_tasks=set())
    seen: list[str] = []

    def _fake(name):
        async def _run(arg):
            assert arg is state
            seen.append(name)
        return _run

    patches = [patch(t, _fake(t)) for t in _TARGETS]
    for p in patches:
        p.start()
    try:
        start_startup_reconcilers(state)
        assert len(state._background_tasks) == len(_TARGETS)
        await asyncio.gather(*list(state._background_tasks))
    finally:
        for p in patches:
            p.stop()
    assert sorted(seen) == sorted(_TARGETS)
