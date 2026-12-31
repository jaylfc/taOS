"""Council store wiring holder (tsk-77aqt4).

The council family (role registry, member store, gauge store) is opened,
initialised under the store registry in the app lifespan and closed together,
so it lives in one small holder instead of being wired inline in app.py, which
sits exactly at its file-size baseline. Construct with open_council_stores,
publish onto app.state with CouncilStores.attach_to, and the gauge store is
named here so the store-wiring gate's name check sees it without app.py growing.
"""
from __future__ import annotations

from pathlib import Path

from tinyagentos.council.gauge_store import GaugeStore
from tinyagentos.council.member_store import MemberStore
from tinyagentos.council.role_registry import RoleRegistry

#: Re-exported so app.py can name GaugeStore for the store-wiring gate's name
#: check without a second import (same pattern as device_stores.LockFeedTokenStore).
__all__ = ["CouncilStores", "GaugeStore", "open_council_stores"]


class CouncilStores:
    """The council-family stores, opened and closed as a unit."""

    def __init__(
        self,
        roles: RoleRegistry,
        members: MemberStore,
        gauges: GaugeStore,
    ) -> None:
        self.roles = roles
        self.members = members
        self.gauges = gauges

    @property
    def all(self) -> list:
        """The stores to hand to the store registry's init_all."""
        return [self.roles, self.members, self.gauges]

    async def close(self) -> None:
        """Close all three. Idempotent; the shutdown backstop also closes any
        registered store, so a double close is a harmless no-op."""
        await self.roles.close()
        await self.members.close()
        await self.gauges.close()

    def attach_to(self, app) -> None:
        """Publish the stores onto app.state under the names the routes read
        (routes/council.py reads request.app.state.council_roles /
        council_members / council_gauges)."""
        app.state.council_roles = self.roles
        app.state.council_members = self.members
        app.state.council_gauges = self.gauges


def open_council_stores(data_dir: Path) -> CouncilStores:
    """Open the council role registry, member store and gauge store. Schema
    init runs under the store registry in the app lifespan, not here."""
    db = data_dir / "council.db"
    return CouncilStores(
        RoleRegistry(db),
        MemberStore(db),
        GaugeStore(db),
    )