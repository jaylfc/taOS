"""Wiring for the todo and agent list stores (tsk-gs5qe4).

The agent list store lives in the SAME database file as TodoStore (todo.db) and
is the only master. This module builds both stores and registers the agent
list router, so ``app.py`` stays at its size limit: the wiring lives here, in
``tinyagentos/todo/``, and app.py only calls functions.

``build_todo_stores(data_dir)`` constructs TodoStore and AgentListStore over
the same ``todo.db`` and returns the pair. ``register_agent_list_routes(app)``
attaches the store to ``app.state`` and mounts the router. Both are called from
the app lifespan / create_app; neither grows app.py.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def build_todo_stores(data_dir):
    """Construct TodoStore and AgentListStore over the same todo.db.

    Returns ``(todo_store, agent_list_store)``. The agent list store is the
    only master for the agent lists; the person's own To do and a project's own
    lists stay exactly as they are, and ProjectsDBStore gets no row, no copy
    and no reference.
    """
    from tinyagentos.todo.agent_list_store import AgentListStore
    from tinyagentos.todo.todo_store import TodoStore

    todo_store = TodoStore(data_dir / "todo.db")
    agent_list_store = AgentListStore(data_dir / "todo.db")
    return todo_store, agent_list_store


def register_agent_list_routes(app, todo_store, agent_list_store):
    """Attach the todo and agent list stores to app.state and mount the router.

    Mounted with the shared CSRF dependency, exactly like every other router:
    agents call these routes with their own Bearer local token (which
    ``verify_csrf`` exempts), and a person's cookie session must echo the CSRF
    header. The per-route authorization (``authorize``) fences an agent to its
    own list and a person to their own agents, so a mutating request still has
    to prove the agent or person identity on top of CSRF.
    """
    from fastapi import Depends

    from tinyagentos.middleware.csrf import verify_csrf
    from tinyagentos.routes.agent_lists import router as agent_lists_router

    app.state.todo_store = todo_store
    app.state.agent_list_store = agent_list_store
    app.include_router(agent_lists_router, dependencies=[Depends(verify_csrf)])
    logger.info("agent list routes registered")
