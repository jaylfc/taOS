"""RED test for the lock-feed wiring rework (lead msg 9760, tsk-iwcu2s).

The lead ruled that #4781's semicolon statement-joins in app.py and
routes/__init__.py "game the size ratchet" and must be undone structurally,
net zero lines. These tests pin the structural fix:

(a) no NEW semicolon statement-joins beyond the two pre-existing ones that
    dev already carries (app.py wire_drain, routes/__init__.py drain_router);
(b) app.py and routes/__init__.py stay at or below their size-ratchet
    baselines (no growth);
(c) the lock-feed store is still wired: LockFeedTokenStore is referenced in
    app.py (the store-wiring gate's name-level check) and attached to
    app.state under the name the route reads;
(d) the lock-feed wiring lives in a dedicated helper module (moved code out,
    not joined in).

Run: python -m pytest tests/test_lock_feed_wiring.py -v
"""
from __future__ import annotations

import json
import tokenize
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP_PY = REPO / "tinyagentos" / "app.py"
ROUTES_INIT = REPO / "tinyagentos" / "routes" / "__init__.py"
BASELINE = REPO / "docs" / "file-size-baseline.json"

def _code_joins(path: Path) -> list[tuple[int, str]]:
    """Every code-level semicolon statement-join in *path* (tokenize-based, so
    ';' inside strings/comments is skipped). Returns (lineno, line_text)."""
    with path.open("rb") as fh:
        toks = list(tokenize.tokenize(fh.readline))
    lines = path.read_text(encoding="utf-8").splitlines()
    joins = []
    for tok in toks:
        if tok.type == tokenize.OP and tok.string == ";":
            ln = tok.start[0]
            joins.append((ln, lines[ln - 1].strip()))
    return joins


def _baseline_for(rel: str) -> int | None:
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    return data.get(rel)


def test_app_py_has_no_semicolon_joins():
    """The lead's rule (msg 9760 + 9797): never join statements to meet the
    size ratchet. app.py must carry NO code-level semicolon statement-joins,
    including the pre-existing wire_drain one, which the lead ordered split
    properly inside a helper (msg 9797: "Those joins slipped through on
    #4593, my miss")."""
    joins = _code_joins(APP_PY)
    assert not joins, (
        "app.py carries semicolon statement-joins that game the size ratchet "
        f"(lead msg 9760/9797): {joins}"
    )


def test_routes_init_has_no_semicolon_joins():
    """Same rule for routes/__init__.py: the lock_feed joins AND the
    pre-existing drain_router join must all be undone (lead msg 9797)."""
    joins = _code_joins(ROUTES_INIT)
    assert not joins, (
        "routes/__init__.py carries semicolon statement-joins that game the "
        f"size ratchet (lead msg 9760/9797): {joins}"
    )


def test_app_py_within_size_ratchet_baseline():
    """The structural fix must be net zero: app.py may not grow past its
    baseline (2666)."""
    limit = _baseline_for("tinyagentos/app.py")
    assert limit is not None, "app.py missing from the size-ratchet baseline"
    count = len(APP_PY.read_text(encoding="utf-8").splitlines())
    assert count <= limit, f"app.py grew: {count} > baseline {limit}"


def test_routes_init_within_size_ratchet_baseline():
    limit = _baseline_for("tinyagentos/routes/__init__.py")
    assert limit is not None, "routes/__init__.py missing from the baseline"
    count = len(ROUTES_INIT.read_text(encoding="utf-8").splitlines())
    assert count <= limit, f"routes/__init__.py grew: {count} > baseline {limit}"


def test_lock_feed_store_still_wired_in_app_py():
    """The store-wiring gate needs LockFeedTokenStore referenced in app.py,
    and the route reads app.state.lock_feed_store (set by the holder's
    attach_to). The structural fix must keep both."""
    src = APP_PY.read_text(encoding="utf-8")
    assert "LockFeedTokenStore" in src, (
        "LockFeedTokenStore no longer referenced in app.py: the store-wiring "
        "gate will fail and the store may be unreachable"
    )
    # The holder attaches both stores onto app.state; app.py reaches the
    # lock-feed store through device_stores.lock_feed / .attach_to, and the
    # route reads request.app.state.lock_feed_store (set in device_stores.py).
    assert "device_stores" in src and "attach_to" in src, (
        "app.py no longer attaches the device/lock-feed stores; the lock-feed "
        "route reads request.app.state.lock_feed_store"
    )


def test_lock_feed_wiring_moved_out_to_helpers():
    """The lead's fix is structural: move code out (lead msg 9797 option (a)+(b)).
    The lock-feed store create/close/state wiring lives in tinyagentos/device_stores.py
    and the cluster/drain/lock_feed router wiring lives in tinyagentos/routes/
    cluster_group.py, not joined into app.py / routes/__init__.py. Pin that both
    helper modules exist and app.py / routes use them.
    """
    store_helper = REPO / "tinyagentos" / "device_stores.py"
    router_helper = REPO / "tinyagentos" / "routes" / "cluster_group.py"
    assert store_helper.exists(), (
        "expected tinyagentos/device_stores.py: the lock-feed store wiring must "
        "move out of app.py into a holder (lead msg 9797 option (a))"
    )
    assert router_helper.exists(), (
        "expected tinyagentos/routes/cluster_group.py: the cluster/drain/lock_feed "
        "router wiring must move out of routes/__init__.py into a group helper "
        "(lead msg 9797 option (b))"
    )
    app_src = APP_PY.read_text(encoding="utf-8")
    assert "device_stores" in app_src, (
        "app.py does not use the device_stores holder; the store wiring was "
        "not moved out"
    )
    routes_src = ROUTES_INIT.read_text(encoding="utf-8")
    assert "cluster_group" in routes_src, (
        "routes/__init__.py does not use the cluster_group helper; the router "
        "wiring was not moved out"
    )