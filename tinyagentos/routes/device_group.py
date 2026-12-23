"""Device-family router group: the CSRF-exempt device-bearer routers.

Moved out of routes/__init__.py (register_all_routers) so that file stays
within its size-ratchet baseline by a structural split, not by squeezing
lines. Same routers, same order, same (absent) dependencies as before; the
call site in register_all_routers sits where the inline block used to be, so
the overall mount order is unchanged.
"""
from __future__ import annotations

from fastapi import FastAPI


def include_device_routers(app: FastAPI) -> None:
    """Register the device pairing, voice, state and avatar routers WITHOUT
    the CSRF dependency."""
    # CSRF-exempt like peer_router: the pairing endpoints are called by an
    # external device that has no session cookie yet (the opaque
    # pair_request_id is the capability); CSRF is a cookie-auth defence.
    # The owner's dialog routes come first, so "active" is never read as a
    # request id; they check the session and CSRF themselves.
    from tinyagentos.routes.device_pair_dialog import router as device_pair_dialog_router
    app.include_router(device_pair_dialog_router)

    from tinyagentos.routes.device_pair_requests import router as device_pair_requests_router
    app.include_router(device_pair_requests_router)

    # A device removing its own pairing: device-bearer only, so CSRF-exempt.
    from tinyagentos.routes.device_self import router as device_self_router
    app.include_router(device_self_router)

    # Device voice (S6/S6b): device-bearer only, so CSRF-exempt like the pair
    # routes (the bearer is not an ambient cookie credential).
    from tinyagentos.routes.device_voice import router as device_voice_router
    app.include_router(device_voice_router)

    # Device state (S2b): device-bearer only, so CSRF-exempt like the pair
    # routes (the bearer is not an ambient cookie credential).
    from tinyagentos.routes.device_state import router as device_state_router
    app.include_router(device_state_router)

    # Device avatar (S2b/S3): device-bearer only, so CSRF-exempt like the pair
    # routes (the bearer is not an ambient cookie credential).
    from tinyagentos.routes.device_avatar import router as device_avatar_router
    app.include_router(device_avatar_router)
