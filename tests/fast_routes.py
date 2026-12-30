"""Mount the same routers on many apps without analysing their routes each time.

FastAPI reads the signature of every endpoint again for each app a router is
included in. With about 1,400 routes that was four fifths of the time a test
spent on its fresh app. The result is the same every time, so it is worked out
once per test process. Each app still gets its own route objects, bound to
itself, so ``app.dependency_overrides`` of one app never reaches another.

Only for tests, installed by conftest.py: taOS itself mounts its routers once.
tests/test_fast_routes.py holds both ways against each other.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager

from fastapi.datastructures import DefaultPlaceholder
from fastapi.routing import (
    APIRoute, APIRouter, APIWebSocketRoute, _merge_lifespan_context, get_websocket_app, request_response,
    websocket_session,
)
from starlette.routing import Route

real_include = APIRouter.include_router
_built: dict[tuple, tuple[tuple, list]] = {}


def _is_default(name: str, value) -> bool:
    """app.include_router names every argument, also the ones nobody gave."""
    return value is None or isinstance(value, DefaultPlaceholder) or (name == "include_in_schema" and value is True)


def _setting(value) -> int:
    return id(value.value if isinstance(value, DefaultPlaceholder) else value)


def _key(target: APIRouter, router: APIRouter, prefix: str, dependencies: list) -> tuple:
    """Everything the built routes depend on, by identity."""
    return (
        id(router), prefix, tuple(id(route) for route in router.routes),
        tuple((type(d), id(d.dependency), d.use_cache, d.scope, tuple(getattr(d, "scopes", None) or ())) for d in dependencies),
        _setting(target.default_response_class), _setting(target.generate_unique_id_function),
        _setting(target.strict_content_type), target.deprecated, target.include_in_schema,
    )


def _bound(route, target: APIRouter):
    """A copy of *route* that answers for *target*'s app."""
    route = copy.copy(route)
    provider = target.dependency_overrides_provider
    if isinstance(route, APIRoute):
        route.dependency_overrides_provider = provider
        route.app = request_response(route.get_route_handler())
    elif isinstance(route, APIWebSocketRoute):
        route.app = websocket_session(get_websocket_app(
            dependant=route.dependant, dependency_overrides_provider=provider,
            embed_body_fields=route._embed_body_fields,
        ))
    return route


def _unbound(route):
    """What is kept for the next app must not keep the first one alive."""
    route = copy.copy(route)
    if isinstance(route, APIRoute):
        route.dependency_overrides_provider = route.app = None
    elif isinstance(route, APIWebSocketRoute):
        route.app = None
    return route


def fast_include(self: APIRouter, router: APIRouter, *, prefix: str = "", dependencies=None, **other) -> None:
    dependencies = list(dependencies or ())
    known = all(isinstance(r, (APIRoute, APIWebSocketRoute)) or type(r) is Route for r in router.routes)
    if not known or any(not _is_default(name, value) for name, value in other.items()):
        return real_include(self, router, prefix=prefix, dependencies=dependencies, **other)
    key = _key(self, router, prefix, dependencies)
    if key in _built:
        self.routes.extend(_bound(route, self) for route in _built[key][1])
        for handler in router.on_startup:
            self.add_event_handler("startup", handler)
        for handler in router.on_shutdown:
            self.add_event_handler("shutdown", handler)
        self.lifespan_context = _merge_lifespan_context(self.lifespan_context, router.lifespan_context)
        return None
    before = len(self.routes)
    real_include(self, router, prefix=prefix, dependencies=dependencies, **other)
    # Kept with it: what the key names by id, so that no id is given out again.
    named = (router, list(router.routes), dependencies, self.default_response_class,
             self.generate_unique_id_function, self.strict_content_type)
    _built[key] = (named, [_unbound(route) for route in self.routes[before:]])
    return None


def install() -> None:
    APIRouter.include_router = fast_include


@contextmanager
def the_normal_way():
    """FastAPI as it is, for a test that compares or checks the mounting itself."""
    before = APIRouter.include_router
    APIRouter.include_router = real_include
    try:
        yield
    finally:
        APIRouter.include_router = before
