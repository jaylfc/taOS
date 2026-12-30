"""One-shot reconcilers the controller starts once its state is ready.

Each one runs as a supervised background task (logged if it raises, cancelled
on shutdown) so a slow or failing check never holds up start-up.
"""
from __future__ import annotations

from tinyagentos.task_utils import _create_supervised_task


def start_startup_reconcilers(state) -> None:
    """Start every start-up reconciler as a supervised background task."""
    tasks = state._background_tasks

    # Gateway cutover: point every agent proxy device still on an old
    # LiteLLM port at the gateway agent listener (there is no LiteLLM to
    # go back to). A no-op unless __main__ recorded the listener port.
    from tinyagentos.llm_gateway.cutover import run_startup_reconcile
    _create_supervised_task(run_startup_reconcile(state), tasks)

    from tinyagentos.agent_controller_listener import run_startup_reconcile as _agent_ctl_reconcile
    _create_supervised_task(_agent_ctl_reconcile(state), tasks)

    from tinyagentos.qmd_service import run_qmd_service_check
    _create_supervised_task(run_qmd_service_check(state), tasks)

    # Store service apps listen on loopback: move any app installed before
    # that rule onto 127.0.0.1 (owner-opened apps are left as they are).
    from tinyagentos.installers.exposure_migration import run_port_exposure_migration
    _create_supervised_task(run_port_exposure_migration(state), tasks)
