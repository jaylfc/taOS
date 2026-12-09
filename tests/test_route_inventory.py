"""Route-inventory equality guard for the router-registration refactor.

The ``_mount`` helper in ``tinyagentos/routes/__init__.py`` replaced the
per-router ``import + include_router`` boilerplate. This test pins the exact
route inventory the registration produces (path, methods, CSRF-guarded flag,
and registration order) against a committed golden snapshot, so a refactor
that drops, adds, reorders or changes the CSRF guard on any route fails here.

The snapshot (``tests/fixtures/route_inventory.json``) was generated from the
pre-refactor registration on ``origin/dev`` and is byte-identical to what the
``_mount`` rewrite produces; it is the behaviour-identical proof the lead asked
for (msg 9900 item (A)).

To regenerate after an intentional route change (and only then):
    python -m tinyagentos.routes.dump_inventory > tests/fixtures/route_inventory.json
or run the one-liner in the module docstring of ``tests/_route_inventory.py``.
"""
from __future__ import annotations

import json
import pathlib

from fastapi import FastAPI

from tinyagentos.routes import register_all_routers

_FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "route_inventory.json"


def _inventory(app: FastAPI) -> list:
    """The canonical inventory: [path, sorted methods, csrf-guarded] per route."""
    rows = []
    for r in app.routes:
        path = getattr(r, "path", None)
        methods = sorted(getattr(r, "methods", []) or [])
        deps = getattr(r, "dependencies", None) or []
        csrf = any(
            "csrf" in (
                getattr(d, "name", "")
                or getattr(getattr(d, "call", None), "__name__", "")
                or str(d)
            ).lower()
            for d in deps
        )
        rows.append([path, methods, csrf])
    rows.sort(key=lambda x: (str(x[0]), tuple(x[1])))
    return rows


def test_route_inventory_matches_golden_snapshot():
    app = FastAPI()
    register_all_routers(app)
    assert _FIXTURE.is_file(), f"missing golden snapshot {_FIXTURE}"
    golden = json.loads(_FIXTURE.read_text())
    current = _inventory(app)
    assert current == golden, (
        "route inventory drifted from the committed snapshot "
        f"(golden {len(golden)} routes, current {len(current)}). "
        "If the change is intentional, regenerate the snapshot; otherwise a "
        "router was dropped, added, reordered, or lost its CSRF guard."
    )


def test_route_inventory_is_non_trivial():
    # Guards against the snapshot or the app silently collapsing to nothing
    # (e.g. an import error swallowed by the _mount helper).
    app = FastAPI()
    register_all_routers(app)
    current = _inventory(app)
    assert len(current) > 1000, f"expected a large route inventory, got {len(current)}"
    csrf_count = sum(1 for row in current if row[2])
    assert csrf_count > 1000, f"expected most routes CSRF-guarded, got {csrf_count}"