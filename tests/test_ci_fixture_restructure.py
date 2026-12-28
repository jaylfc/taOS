"""RED tests for tsk-jehqv3 (jaylfc/taOS#2044): CI fixture / data-guard fix.

Scope decided by measurement (see PR body). Hognek's card assumed the shared
client fixture's per-test cost was the serial store re-init (~30s/test). Timing
on this host refutes that: ``create_app`` alone is ~1.7s (FastAPI route
registration -- production code), the serial close-then-init of all 85 registry
stores is 0.06s, and the registry's parallel ``init_all`` is 0.11s (i.e. the
"parallel" path is SLOWER, not faster). So there is no safe measured reduction
in the fixture's store init, and caching/sharing the app would weaken per-test
isolation (the card forbids that). This card therefore delivers the one real,
safe item it names:

  * ``tests/_data_guard_plugin.py::pytest_testnodedown`` reads ``node.workeroutput``
    unguarded. Under xdist a worker that crashes before publishing its output has
    no ``workeroutput`` attribute, so the controller-side hook raised
    ``AttributeError`` and masked the real worker failure. The hook must tolerate a
    node without ``workeroutput`` and collect nothing in that case.

The remaining tests are isolation guards that pass in both RED and GREEN states
(they pin behaviour we must NOT change): the app fixture stays function-scoped so
each test gets a fresh, isolated app.
"""

from __future__ import annotations

import inspect

import _data_guard_plugin as guard
import pytest
import tests.conftest as conftest_mod


@pytest.fixture(autouse=True)
def _own_mutation_list(monkeypatch):
    """The guard is live in this very run: a name left in its real list fails the run."""
    monkeypatch.setattr(guard, "_XDIST_CONTROLLER_MUTATIONS", [])


class _BareNode:
    """An xdist node that never published worker output (crashed worker)."""


def test_testnodedown_tolerates_node_without_workeroutput():
    """RED: the hook must not raise AttributeError on a node lacking workeroutput."""
    guard.pytest_testnodedown(_BareNode(), error=RuntimeError("worker died"))
    # A bare node contributes no mutations and must not raise.
    assert guard._XDIST_CONTROLLER_MUTATIONS == []


def test_testnodedown_still_collects_real_mutations():
    """Guard the guard: a node that DID report mutations is still collected.
    Passes in both RED and GREEN states."""

    class _Node:
        workeroutput = {"data_mutations": ["data/stray.db"]}

    guard.pytest_testnodedown(_Node(), error=None)
    assert "data/stray.db" in guard._XDIST_CONTROLLER_MUTATIONS


def test_testnodedown_tolerates_empty_workeroutput():
    """A node whose workeroutput is an empty dict collects nothing, no raise.
    Passes in both RED and GREEN states (.get already handles the missing key)."""

    class _Node:
        workeroutput: dict = {}

    guard.pytest_testnodedown(_Node(), error=None)
    assert guard._XDIST_CONTROLLER_MUTATIONS == []


def test_client_fixture_still_isolates_each_test():
    """Isolation guard: the app fixture must stay function-scoped so each test
    gets a fresh app (no shared mutable state across tests). Passes in both RED
    and GREEN states -- it pins behaviour the card forbids us from changing."""
    app_src = inspect.getsource(conftest_mod.app)
    assert "create_app" in app_src
    fixture = conftest_mod.app
    scope = getattr(fixture, "_pytestfixturefunction", None)
    scope_name = getattr(scope, "scope", "function")
    assert scope_name == "function", (
        "the app fixture must stay function-scoped to preserve per-test "
        "isolation (no shared mutable state across tests)"
    )
