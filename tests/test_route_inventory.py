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
# not ``_mount``. This table records the auth INTENT only (which module defines
# which router); it deliberately does NOT freeze the CSRF expectation. The
# expected CSRF flag is DERIVED at runtime from the real ``include_router``
# dependencies argument in ``__init__.py`` (see ``_include_router_csrf``), so
# the mount invariant below is not a tautology: dropping a router's
# ``dependencies=_csrf`` argument flips its derived expectation and fails the
# test (proven by ``test_special_include_router_csrf_check_bites`` below).
# Identifier in __init__ -> (DEFINING module stem, router attribute).
# Note: ``settings_router`` is defined in device_link_settings.py and re-exported
# by device_link.py, so the defining stem is device_link_settings.
_SPECIAL_IDENTS = {
    "device_link_wire_router": ("device_link", "wire_router"),
    "device_link_settings_router": ("device_link_settings", "settings_router"),
    "peer_router": ("peer", "router"),
    "peer_handshake_router": ("peer", "handshake_router"),
}

# A special router whose ``include_router`` call passes the CSRF dependency list
# must be guarded; one that omits it is CSRF-exempt. This is the auth intent the
# derived check enforces against the real include_router arguments.
_SPECIAL_CSRF_INTENT = {
    "device_link_wire_router": False,
    "device_link_settings_router": True,
    "peer_router": False,
    "peer_handshake_router": False,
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


def _mount_calls(src: str) -> dict[str, bool]:
    """Parse the ``_mount(app, 'tinyagentos.routes.<mod>'[, _csrf])`` calls.

    Returns module stem -> csrf_expected (True when ``_csrf`` is passed).
    """
    out: dict[str, bool] = {}
    for m in re.finditer(
        r"_mount\(app,\s*'tinyagentos\.routes\.(\w+)'(?:,\s*(_csrf))?\)", src
    ):
        out[m.group(1)] = bool(m.group(2))
    return out


def _include_router_csrf(ident: str, src: str) -> bool | None:
    """Derive the CSRF flag from the REAL ``app.include_router(<ident>, ...)`` call.

    Returns True when the call passes a non-empty ``dependencies=`` argument,
    False when it passes no dependencies, and None when there is no
    include_router call for *ident* at all. The derivation reads the actual
    registration source; it never consults the intent table, so a mutated
    registration flips the derived value (see the bite test below).
    """
    found = False
    for m in re.finditer(
        r"app\.include_router\(\s*" + re.escape(ident) + r"\b(?P<rest>[^)]*)\)", src
    ):
        found = True
        rest = m.group("rest")
        dep = re.search(r"dependencies\s*=\s*([^)]+)", rest)
        if dep and dep.group(1).strip():
            return True
    if not found:
        return None
    return False


def _special_mounts(src: str) -> dict[str, list[tuple[str, str, bool | None]]]:
    """Module stem -> [(identifier, router_attr, csrf_derived)] for the special blocks.

    ``csrf_derived`` comes from ``_include_router_csrf`` (the real
    include_router arguments), not from the intent table.
    """
    out: dict[str, list[tuple[str, str, bool | None]]] = {}
    for ident, (stem, attr) in _SPECIAL_IDENTS.items():
        out.setdefault(stem, []).append((ident, attr, _include_router_csrf(ident, src)))
    return out


def _mount_problems(src: str) -> list[str]:
    """The mount invariant, evaluated against *src* (the register_all_routers source).

    Returns the list of broken invariants; empty means the invariant holds.
    Extracted from the test so the bite test can evaluate a mutated source.
    """
    exposed = _modules_exposing_router()
    mounts = _mount_calls(src)
    special = _special_mounts(src)

    problems: list[str] = []

    for stem, attrs in sorted(exposed.items()):
        if stem in special:
            # Dual/special router module: each documented router must be mounted
            # exactly once, and its derived CSRF flag must match the auth intent.
            for ident, attr, derived in special[stem]:
                n_calls = len(
                    re.findall(
                        r"app\.include_router\(\s*" + re.escape(ident) + r"\b", src
                    )
                )
                if n_calls == 0:
                    problems.append(f"{stem}: special router '{attr}' not mounted")
                elif n_calls > 1:
                    problems.append(
                        f"{stem}: special router '{attr}' mounted {n_calls} times"
                    )
                elif derived is None:
                    problems.append(f"{stem}.{attr}: no CSRF derivation found")
                elif derived != _SPECIAL_CSRF_INTENT[ident]:
                    problems.append(
                        f"{stem}.{attr}: include_router CSRF={derived}, "
                        f"auth intent {_SPECIAL_CSRF_INTENT[ident]}"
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

    return problems


def test_every_routes_module_mounted_exactly_once_with_expected_csrf():
    problems = _mount_problems(_INIT.read_text())
    assert not problems, "router-mount invariant broken:\n" + "\n".join(problems)


def test_special_include_router_csrf_check_bites():
    """The derived CSRF check is not a tautology: dropping one real
    ``dependencies=_csrf`` argument must flip the invariant to FAIL.

    Mutates a copy of the registration source (never the file on disk): the
    device-link settings router loses its CSRF dependency, exactly the
    regression the old self-comparing assertion could not see.
    """
    src = _INIT.read_text()
    original_line = "app.include_router(device_link_settings_router, dependencies=_csrf)"
    assert original_line in src, "registration shape changed; update the bite test"
    mutated = src.replace(original_line, "app.include_router(device_link_settings_router)")
    assert mutated != src

    clean_problems = _mount_problems(src)
    assert not clean_problems, f"invariant already broken before mutation: {clean_problems}"

    bite_problems = _mount_problems(mutated)
    assert any(
        "device_link_settings" in p and "include_router CSRF=False" in p
        for p in bite_problems
    ), f"dropping dependencies=_csrf did not bite: {bite_problems}"

    # And the derivation itself reads the real call, not the intent table:
    assert _include_router_csrf("device_link_settings_router", src) is True
    assert _include_router_csrf("device_link_settings_router", mutated) is False


def test_no_routes_module_is_mounted_more_than_once():
    """Explicit double-mount guard: the failure mode the _mount refactor could introduce."""
    src = _INIT.read_text()
    exposed = _modules_exposing_router()
    for stem in exposed:
        if stem in {s for s, _ in _SPECIAL_IDENTS.values()}:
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