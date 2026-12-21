"""Round-3 state dir guards for scripts/install-worker.sh in-place mode.

Card tsk-4dfk6e, review of 1c9497d75. Uses the self-contained harness from
test_install_worker_in_place_hardening.py (function extraction + PATH stubs).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_install_worker_in_place_hardening import (  # noqa: E402
    INSTALL_SCRIPT,
    _first_call_line,
    _run,
    pytestmark,  # noqa: F401  (bash required)
)


# --------------------------------------------------------------------------
# Round 3 (review of 1c9497d75): the state dir's parent stays root-owned, the
# state dir is never a symlink or another service's directory, never inside
# the install dir, and a failed re-run says the worker is left stopped.
# --------------------------------------------------------------------------

def test_ensure_taos_user_keeps_the_worker_root_out_of_taos_hands(tmp_path):
    """The worker root holding the state dir is never chowned to taos: taos
    could then rename `state` and put a symlink in its place, and the next
    root re-run would chmod whatever it points at."""
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "ensure_taos_user"],
        'WORKER_STATE_DIR="/var/lib/taos-cluster-worker/state"\nensure_taos_user\n',
        getent_have_user=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "chown taos /var/lib/taos-cluster-worker\n" not in log + "\n", log


def test_state_dir_check_hands_an_old_taos_owned_root_back_to_root(tmp_path):
    """Installs from before this fix left /var/lib/taos-cluster-worker owned by
    taos; the pre-setup check gives it back to root before anything else."""
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        'WORKER_STATE_DIR="/var/lib/taos-cluster-worker/state"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode == 0, proc.stderr
    if Path("/var/lib/taos-cluster-worker").exists():
        assert "chown root:root /var/lib/taos-cluster-worker" in log, log


def test_state_dir_check_refuses_a_symlink(tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    link = tmp_path / "state"
    link.symlink_to(target)
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        f'WORKER_STATE_DIR="{link}"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode != 0, f"symlinked state dir accepted:\n{proc.stdout}"
    assert "symlink" in proc.stderr


def test_state_dir_check_refuses_a_parent_not_owned_by_root(tmp_path):
    """Outside the worker root the state dir's parent must be root-owned, so no
    other account can swap the state dir after the check. (tmp_path belongs to
    the test user, never root.)"""
    if Path(tmp_path).stat().st_uid == 0:
        pytest.skip("running as root: tmp_path is root-owned")
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        f'WORKER_STATE_DIR="{tmp_path}/state"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode != 0, f"non-root parent accepted:\n{proc.stdout}"


def test_state_dir_check_refuses_another_services_populated_dir(tmp_path):
    """A populated state dir not owned by taos belongs to something else: the
    installer must not chown it to taos and lock that service out."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "other-service.db").write_text("x")
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        f'WORKER_STATE_DIR="{state}"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode != 0, f"populated foreign dir accepted:\n{proc.stdout}"
    assert "not owned by taos" in proc.stderr


def test_state_dir_check_accepts_a_fresh_path_under_a_root_owned_parent(tmp_path):
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        'WORKER_STATE_DIR="/taos-test-no-such-state-dir"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode == 0, proc.stderr


def test_guard_state_dir_refuses_a_path_inside_the_install_dir(tmp_path):
    """The install dir is moved aside and re-cloned; a state dir inside it would
    be moved away with it (and would make a fresh install dir non-empty)."""
    for bad in ("/opt/tinyagentos/state", "/opt/tinyagentos"):
        proc, _ = _run(
            tmp_path,
            ["log", "warn", "die", "validate_worker_state_dir"],
            f'export TAOS_INSTALL_DIR=/opt/tinyagentos TAOS_WORKER_STATE_DIR="{bad}"\n'
            "validate_worker_state_dir\n",
        )
        assert proc.returncode != 0, f"{bad} inside the install dir accepted"
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "validate_worker_state_dir"],
        "export TAOS_INSTALL_DIR=/opt/tinyagentos TAOS_WORKER_STATE_DIR=/opt/taos/state\n"
        "validate_worker_state_dir\n",
    )
    assert proc.returncode == 0, proc.stderr


def test_failed_rerun_warns_that_the_worker_is_still_stopped(tmp_path):
    """A re-run stops the unit first; if a later step fails, the exit must say
    the worker is left stopped. A run that finishes says nothing."""
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "in_place_exit_warning"],
        "IN_PLACE_UNIT_STOPPED=1\ntrap in_place_exit_warning EXIT\nfalse\n",
    )
    assert proc.returncode != 0
    assert "still stopped" in proc.stderr, proc.stderr
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "in_place_exit_warning"],
        "IN_PLACE_UNIT_STOPPED=1\ntrap in_place_exit_warning EXIT\nIN_PLACE_DONE=1\n",
    )
    assert proc.returncode == 0
    assert "still stopped" not in proc.stderr


def test_every_in_place_setup_helper_is_defined_before_dispatch(tmp_path):
    """in_place_host_setup runs from the top-level dispatch_phase call, so every
    function it calls must be defined above that line (bash looks functions up
    when the call runs: a later definition is `command not found`)."""
    text = INSTALL_SCRIPT.read_text()
    dispatch = _first_call_line(text, "dispatch_phase")
    for name in ("check_state_dir_on_disk", "in_place_exit_warning", "in_place_host_setup"):
        m = re.search(rf"^{name}\(\)", text, re.MULTILINE)
        assert m, name
        defined = text[: m.start()].count("\n") + 1
        assert defined < dispatch, f"{name} defined at {defined}, after dispatch_phase at {dispatch}"
