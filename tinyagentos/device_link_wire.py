"""One signed-request gate for every ``/api/device-link/v1/*`` route.

Wire routes are not behind a session, so authentication must not depend on
each handler remembering to call it. ``SignedWireRoute`` is the route class of
the wire router: it authenticates the request before the handler runs and
hands the verified peer and envelope to the handler on ``request.state``.

Every wire path must be declared here. A path that is in neither table is
refused (fail closed), and a test requires the declared paths, the router's
routes and the auth middleware's exempt list to be the same set.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from tinyagentos.device_link import (
    DOMAIN_DECISION_ANSWER,
    DOMAIN_NOTIFICATIONS,
    DOMAIN_NOTIFICATIONS_STATE,
    DeviceLinkAuthError,
)

logger = logging.getLogger(__name__)

WIRE_PREFIX = "/api/device-link/v1"

#: path -> (envelope domain, verify_inbound options)
SIGNED_WIRE_DOMAINS: dict[str, tuple[str, dict[str, Any]]] = {
    f"{WIRE_PREFIX}/notifications": (DOMAIN_NOTIFICATIONS, {"require_receive_opt_in": True}),
    f"{WIRE_PREFIX}/notifications/state": (DOMAIN_NOTIFICATIONS_STATE, {"require_receive_opt_in": True}),
    f"{WIRE_PREFIX}/decisions/answer": (
        DOMAIN_DECISION_ANSWER,
        {"require_receive_opt_in": False, "require_answer_enabled": True},
    ),
}

#: Paths with no paired peer yet; each does its own proof check and is rate limited.
PUBLIC_WIRE_PATHS = frozenset({f"{WIRE_PREFIX}/link/redeem"})


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _refuse(code: str, detail: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail}, status_code=status_code)


class SignedWireRoute(APIRoute):
    def get_route_handler(self) -> Callable:
        inner = super().get_route_handler()
        path = self.path

        async def gated(request: Request) -> Response:
            store = getattr(request.app.state, "device_link", None)
            if store is None:
                return _refuse("unavailable", "device-link unavailable", 503)
            key = client_key(request)
            if store.wire_failures.blocked(key):
                return _refuse("rate_limited", "too many refused requests", 429)
            if path in PUBLIC_WIRE_PATHS:
                response = await inner(request)
                if response.status_code >= 400:
                    store.wire_failures.record(key)
                return response
            spec = SIGNED_WIRE_DOMAINS.get(path)
            if spec is None:
                logger.error("device_link: wire path %s has no declared domain; refusing", path)
                return _refuse("undeclared_route", "route is not declared", 404)
            domain, options = spec
            try:
                envelope = await request.json()
            except Exception:
                store.wire_failures.record(key)
                hook = getattr(store, "audit_wire_refusal", None)
                if hook is not None:
                    await hook(
                        path=path, request=request, envelope=None,
                        error=DeviceLinkAuthError(400, "malformed_json", "body is not JSON"),
                    )
                return _refuse("malformed_json", "body is not JSON", 400)
            try:
                peer = await store.verify_inbound(
                    auth_header=request.headers.get("authorization", ""),
                    envelope=envelope,
                    expected_domain=domain,
                    **options,
                )
            except DeviceLinkAuthError as exc:
                store.wire_failures.record(key)
                hook = getattr(store, "audit_wire_refusal", None)
                if hook is not None:
                    await hook(path=path, request=request, envelope=envelope, error=exc)
                return _refuse(exc.code, exc.detail, exc.status_code)
            request.state.dl_peer = peer
            request.state.dl_envelope = envelope
            return await inner(request)

        return gated
