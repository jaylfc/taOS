"""Routes of removed worker services, kept only until the work already begun on them ends."""
from __future__ import annotations

from collections.abc import Callable

from tinyagentos.worker.service_manifest import ServiceManifest

# The controller renews a hold every 60 s and polls a picture every second, so
# three quiet minutes mean that nobody is waiting for this service any more.
DRAIN_IDLE_S = 180.0
# What only the job that holds the engine may still ask for.
_HOLDER_ONLY = {"/engine/load", "/engine/unload", "/engine/renew", "/prompt"}
_CLEANUP_PATHS = {"/free", "/interrupt"}


class DrainingRoutes:
    """Knows which services have work in progress and keeps their route after removal."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self.routes: dict[str, ServiceManifest] = {}
        self._in_flight: dict[str, int] = {}
        self._pictures: dict[str, int] = {}
        self._seen: dict[str, float] = {}

    def begin(self, sid: str) -> None:
        self._in_flight[sid] = self._in_flight.get(sid, 0) + 1
        self._seen[sid] = self._clock()

    def end(self, sid: str, method: str, path: str, status: int | None) -> None:
        """A request ended. ``status`` is None when it was cancelled or raised."""
        left = self._in_flight.get(sid, 0) - 1
        if left > 0:
            self._in_flight[sid] = left
        else:
            self._in_flight.pop(sid, None)
        self._seen[sid] = self._clock()
        if status is None or not 200 <= status < 300:
            return
        if method.upper() == "POST" and path == "/prompt":
            self._pictures[sid] = self._pictures.get(sid, 0) + 1
        elif method.upper() == "GET" and path == "/view" and self._pictures.get(sid):
            self._pictures[sid] -= 1

    def _quiet(self, sid: str) -> bool:
        if self._in_flight.get(sid):
            return False
        seen = self._seen.get(sid)
        return seen is None or self._clock() - seen >= DRAIN_IDLE_S

    def replace(self, old: dict[str, ServiceManifest], new: dict[str, ServiceManifest], holders: dict[str, str],
                *, link_down: bool = False) -> None:
        """The manifests changed: keep the route of a removed service that is still at work.

        While the link is down that is every managed one: the dead-man has yet to release it, however
        long its grace is. Once the link is back, ``prune`` lets it go as any other."""
        for sid in new:
            self.routes.pop(sid, None)
        for sid, manifest in old.items():
            if sid in new:
                continue
            at_work = self._in_flight.get(sid) or self._pictures.get(sid) or holders.get(sid)
            if (link_down and manifest.ctl is not None) or (at_work and not self._quiet(sid)):
                self.routes[sid] = manifest

    def prune(self) -> None:
        for sid in [s for s in self.routes if self._quiet(s)]:
            del self.routes[sid]
            self._pictures.pop(sid, None)

    @staticmethod
    def allows(method: str, path: str, *, same_holder: bool) -> bool:
        """May this request pass on a removed service? It may end work, never begin new work."""
        if method.upper() == "GET" or path in _CLEANUP_PATHS:
            return True
        # The job that holds the engine was accepted before the removal: its picture may still be asked for.
        return path in _HOLDER_ONLY and same_holder
