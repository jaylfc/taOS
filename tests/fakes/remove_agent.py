"""Shared set-up for the Remove / Restore route tests."""
from __future__ import annotations

import asyncio

from tinyagentos.config import load_config, save_config_locked
from fakes.incus_state import FakeIncus

MARKS = ("user.taos.archived-at", "user.taos.archived-by", "user.taos.archive-id")


async def add_agent(app, slug: str = "gardener", status: str = "running") -> dict:
    config = app.state.config
    agent = {"name": slug, "display_name": slug, "host": "", "color": "", "status": status}
    config.agents.append(agent)
    await save_config_locked(config, config.config_path)
    return agent


def install_fake(monkeypatch, snapshots_allowed: bool) -> FakeIncus:
    # A lock belongs to the event loop it first waited in, and each test has its own.
    lock = asyncio.Lock()
    for module in ("agent_archive", "agent_remove"):
        monkeypatch.setattr(f"tinyagentos.routes.{module}.lifecycle_lock", lock)
    monkeypatch.setattr("tinyagentos.agent_restore_kept.lifecycle_lock", lock)
    fake = FakeIncus(snapshots_allowed=snapshots_allowed)
    monkeypatch.setattr("tinyagentos.containers._run", fake.run)
    return fake


def every_agent_has_a_container(monkeypatch, app) -> FakeIncus:
    """For route tests that are about something else than the container: each
    live agent has a stopped one of its own, and snapshots work."""
    fake = install_fake(monkeypatch, snapshots_allowed=True)
    fake.appear = lambda: [f"taos-agent-{a['name']}" for a in app.state.config.agents]
    return fake


def live(app, slug: str = "gardener") -> dict | None:
    return next((a for a in app.state.config.agents if a["name"] == slug), None)


def entry_for(app, slug: str = "gardener") -> dict | None:
    return next((e for e in app.state.config.archived_agents if e.get("archived_slug") == slug), None)


def saved(app):
    """The settings file as a fresh start would load it."""
    return load_config(app.state.config.config_path)


async def remove(client, slug: str = "gardener"):
    return await client.delete(f"/api/agents/{slug}")


async def restore(client, archive_id: str):
    return await client.post(f"/api/agents/archived/{archive_id}/restore")
