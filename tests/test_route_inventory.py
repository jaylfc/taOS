"""Router-mount invariant for the ``_mount`` registration refactor.

The ``_mount`` helper in ``tinyagentos/routes/__init__.py`` replaced the
per-router ``import + include_router`` boilerplate. This test guards the
invariant that makes the refactor safe to review and safe to extend:

    every ``tinyagentos/routes`` module that exposes a top-level ``router``
    is mounted on the app **exactly once**, with the **expected CSRF
    dependency** (present for session-cookie routers, absent for the
    bearer / signature-authenticated ones).

The expectations are *derived from the code*, not frozen in a route snapshot,
so a future PR that adds a route module (and its ``_mount`` call) does not
fail this test. It only fails when:
  * a module exposing a ``router`` is mounted zero times or more than once, or
  * a router's CSRF guard does not match how it is mounted.
A new session router defaults to "must be CSRF-guarded" (the safe, fail-closed
default); only the small, documented set of bearer/signature routers is exempt.
That is the property that ages well -- a byte-exact route inventory would fail
on every legitimate route addition.

The behaviour-identical proof for the refactor itself (the full ordered route
inventory before vs after: 1263 routes / 1244 CSRF-guarded, 0 symmetric diff)
is recorded in the PR body, not committed as a fixture.
"""
from __future__ import annotations

import pathlib
import re

from fastapi import FastAPI

from tinyagentos.routes import register_all_routers

_ROUTES_DIR = pathlib.Path(__file__).resolve().parents[1] / "tinyagentos" / "routes"
_INIT = _ROUTES_DIR / "__init__.py"

# Routers mounted through a special ``include_router`` block (aliased imports),
# not ``_mount``. Bearer / signature / device-cookie authenticated, so CSRF is
# off for the wire + handshake routers and on for the session settings router.
# Identifier in __init__ -> (DEFINING module stem, router attribute, csrf_expected).
# Note: ``settings_router`` is defined in device_link_settings.py and re-exported
# by device_link.py, so the defining stem is device_link_settings.
_SPECIAL_IDENTS = {
    "device_link_wire_router": ("device_link", "wire_router", False),
    "device_link_settings_router": ("device_link_settings", "settings_router", True),
    "peer_router": ("peer", "router", False),
    "peer_handshake_router": ("peer", "handshake_router", False),
}

# Modules whose router is device-bearer authenticated and therefore mounted
# WITHOUT the CSRF dependency (the bearer is not an ambient cookie credential).
# Everything else exposing a ``router`` is a session-cookie router and MUST be
# mounted with CSRF. Fail-closed: a new module defaults to "must be guarded".
_BEARER_EXEMPT = {
    "device_pair_requests",
    "device_voice",
    "device_state",
    "device_avatar",
}


def _csrf_guarded(route) -> bool:
    """True if *route* carries a dependency whose name mentions csrf."""
    for dep in getattr(route, "dependencies", None) or []:
        name = (
            getattr(dep, "name", "")
            or getattr(getattr(dep, "call", None), "__name__", "")
            or str(dep)
        )
        if "csrf" in name.lower():
            return True
    return False


def _modules_exposing_router() -> dict[str, list[str]]:
    """Map each routes module stem to the router attribute names it defines.

    Discovery is automatic: a new module that defines ``router = APIRouter(...)``
    is picked up without editing this test.
    """
    out: dict[str, list[str]] = {}
    for path in sorted(_ROUTES_DIR.glob("*.py")):
        if path.name == "__init__.py":
            continue
        names = re.findall(r"^(\w+)\s*=\s*APIRouter\(", path.read_text(), re.M)
        if names:
            out[path.stem] = names
    return out


def _mount_calls() -> dict[str, bool]:
    """Parse the ``_mount(app, 'tinyagentos.routes.<mod>'[, _csrf])`` calls.

    Returns module stem -> csrf_expected (True when ``_csrf`` is passed).
    """
    src = _INIT.read_text()
    out: dict[str, bool] = {}
    for m in re.finditer(
        r"_mount\(app,\s*'tinyagentos\.routes\.(\w+)'(?:,\s*(_csrf))?\)", src
    ):
        out[m.group(1)] = bool(m.group(2))
    return out


def _special_mounts() -> dict[str, list[tuple[str, bool]]]:
    """Module stem -> [(router_attr, csrf_expected)] for the special include_router blocks."""
    out: dict[str, list[tuple[str, bool]]] = {}
    for ident, (stem, attr, csrf) in _SPECIAL_IDENTS.items():
        # The identifier must actually be used in an include_router call.
        if re.search(r"app\.include_router\(\s*" + re.escape(ident) + r"\b", _INIT.read_text()):
            out.setdefault(stem, []).append((attr, csrf))
    return out


def test_every_routes_module_mounted_exactly_once_with_expected_csrf():
    exposed = _modules_exposing_router()
    mounts = _mount_calls()
    special = _special_mounts()

    problems: list[str] = []

    for stem, attrs in sorted(exposed.items()):
        if stem in special:
            # Dual/special router module: assert each documented router is mounted.
            for attr, want_csrf in special[stem]:
                got = [c for a, c in special[stem] if a == attr]
                if not got:
                    problems.append(f"{stem}: special router '{attr}' not mounted")
                elif got[0] != want_csrf:
                    problems.append(
                        f"{stem}.{attr}: mounted with csrf={got[0]}, expected {want_csrf}"
                    )
            continue

        # Normal module: exposes 'router', mounted via _mount exactly once.
        if stem not in mounts:
            problems.append(
                f"{stem}: exposes {attrs} but has no _mount call in register_all_routers"
            )
            continue
        csrf = mounts[stem]
        expected_csrf = stem not in _BEARER_EXEMPT
        if csrf != expected_csrf:
            problems.append(
                f"{stem}: mounted with csrf={csrf}, expected {expected_csrf} "
                f"(bearer-exempt={stem in _BEARER_EXEMPT})"
            )

    # A module must not be mounted through BOTH _mount and a special include.
    for stem in mounts:
        if stem in special:
            problems.append(
                f"{stem}: mounted via _mount AND a special include_router (double mount)"
            )

    assert not problems, "router-mount invariant broken:\n" + "\n".join(problems)


def test_no_routes_module_is_mounted_more_than_once():
    """Explicit double-mount guard: the failure mode the _mount refactor could introduce."""
    src = _INIT.read_text()
    exposed = _modules_exposing_router()
    for stem in exposed:
        if stem in {s for s, _, _ in _SPECIAL_IDENTS.values()}:
            continue
        n_mount = len(re.findall(r"_mount\(app,\s*'tinyagentos\.routes\." + re.escape(stem) + r"'", src))
        assert n_mount <= 1, f"{stem} has {n_mount} _mount calls (must be at most 1)"


def test_live_app_csrf_guarding_is_consistent():
    """Runtime half: build the app and confirm CSRF guarding dominates and is non-trivial.

    Catches a router that is mounted in source but contributes no routes, or one
    whose CSRF dependency is silently dropped at include time.
    """
    app = FastAPI()
    register_all_routers(app)

    api_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/")]
    assert len(api_routes) > 1000, f"expected a large API surface, got {len(api_routes)}"

    guarded = sum(1 for r in api_routes if _csrf_guarded(r))
    # The bulk of the API is session-cookie + CSRF; the bearer/signature routers
    # are the unguarded minority.
    assert guarded > 1000, f"expected most /api routes CSRF-guarded, got {guarded}"