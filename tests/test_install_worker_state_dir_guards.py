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


# --------------------------------------------------------------------------
# Round 4 (review of 59d68ef2d): writable ancestors, a shared install dir and
# a leading-zero port are refused.
# --------------------------------------------------------------------------

def test_state_dir_check_refuses_a_parent_other_users_can_write(tmp_path):
    """/tmp is root-owned but world-writable: any user could swap the state
    dir there between the check and the root chmod. Nothing is created."""
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        f'WORKER_STATE_DIR="/tmp/taos-guard-test-{tmp_path.name}"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode != 0, f"world-writable parent accepted:\n{proc.stdout}"
    assert "other users can write" in proc.stderr, proc.stderr


def _install_dir_check(tmp_path, unit_text: str | None, unit_name="taos-firewall.service"):
    inst = tmp_path / "opt-tinyagentos"
    inst.mkdir()
    (inst / "README.md").write_text("x\n")
    units = tmp_path / "units"
    units.mkdir()
    if unit_text is not None:
        (units / unit_name).write_text(unit_text.replace("@INST@", str(inst)))
    return _run(
        tmp_path,
        ["log", "warn", "die", "check_install_dir_not_shared"],
        f'INSTALL_DIR="{inst}"\nTAOS_SYSTEMD_UNIT_DIRS="{units}"\n'
        "check_install_dir_not_shared\n",
    )


def test_install_dir_used_by_another_service_is_refused(tmp_path):
    """A server checkout at the same path feeds other root services; the worker
    install must not hand it to taos."""
    proc, _ = _install_dir_check(tmp_path, "[Service]\nExecStart=@INST@/scripts/fw.sh\n")
    assert proc.returncode != 0, f"shared install dir accepted:\n{proc.stdout}"
    assert "taos-firewall.service" in proc.stderr, proc.stderr


def test_install_dir_used_only_by_the_worker_unit_is_reused(tmp_path):
    proc, _ = _install_dir_check(
        tmp_path, "[Service]\nWorkingDirectory=@INST@\n", unit_name="tinyagentos-worker.service")
    assert proc.returncode == 0, proc.stderr


def test_install_dir_check_runs_before_the_install_dir_is_claimed():
    text = INSTALL_SCRIPT.read_text()
    body = text[text.index("in_place_host_setup() {"):]
    assert body.index("check_install_dir_not_shared") < body.index('chown -R "$(id -un)" "$INSTALL_DIR"')


@pytest.mark.parametrize("port", ["077777", "08", "0x7531"])
def test_incus_port_must_be_plain_decimal(tmp_path, port):
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "validate_incus_port"],
        f'TAOS_INCUS_PORT="{port}"\nvalidate_incus_port\n',
    )
    assert proc.returncode != 0, f"port {port} accepted:\n{proc.stdout}"


# Round 5 (review of 1fb6521ce).

def test_state_dir_check_refuses_a_symlinked_ancestor(tmp_path):
    """A root-owned symlink (here /proc/self/cwd style: any symlink above the
    state dir) must not be trusted by its own owner bits."""
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "check_state_dir_on_disk"],
        f'WORKER_STATE_DIR="{link}/sub/state"\ncheck_state_dir_on_disk\n',
    )
    assert proc.returncode != 0
    assert "symlink" in proc.stderr, proc.stderr


def test_install_dir_check_ignores_a_sibling_with_the_same_prefix(tmp_path):
    proc, _ = _install_dir_check(tmp_path, "[Service]\nExecStart=@INST@-controller/run.sh\n")
    assert proc.returncode == 0, proc.stderr


def test_install_dir_check_matches_the_dir_itself_and_children(tmp_path):
    for text in ("WorkingDirectory=@INST@\n", 'ExecStart="@INST@/x"\n', "ExecStart=@INST@ --a\n",
                 "ExecStart=@INST@\t--a\n", "WorkingDirectory=@INST@\r\n"):
        sub = tmp_path / str(abs(hash(text)))
        sub.mkdir()
        proc, _ = _install_dir_check(sub, f"[Service]\n{text}")
        assert proc.returncode != 0, f"{text!r} not matched"


def test_incus_port_longer_than_five_digits_is_refused(tmp_path):
    # 18446744073709582616 wraps to 31000 in bash arithmetic.
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "validate_incus_port"],
        'TAOS_INCUS_PORT="18446744073709582616"\nvalidate_incus_port\n',
    )
    assert proc.returncode != 0, proc.stdout


# Round 7 (review of 7d7aa6d31).

def test_install_dir_check_catches_a_unit_using_another_symlink_alias(tmp_path):
    """A unit that reaches the checkout through some other symlink still uses
    it: chown -R taos would hand a root service files taos can write."""
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path / "opt-tinyagentos")
    proc, _ = _install_dir_check(tmp_path, f"[Service]\nExecStart={alias}/scripts/fw.sh\n")
    assert proc.returncode != 0, f"symlink alias not caught:\n{proc.stdout}"
    assert "taos-firewall.service" in proc.stderr, proc.stderr


def test_install_dir_check_catches_a_path_list_entry(tmp_path):
    proc, _ = _install_dir_check(tmp_path, "[Service]\nEnvironment=PYTHONPATH=/usr/lib:@INST@/lib\n")
    assert proc.returncode != 0, f"PYTHONPATH entry not caught:\n{proc.stdout}"


# Round 8 (review of 3d397ddae).

def _shared_check(tmp_path, inst, unit_text, mode=None):
    inst.mkdir(parents=True, exist_ok=True)
    (inst / "README.md").write_text("x\n")
    units = tmp_path / "units"
    units.mkdir(exist_ok=True)
    unit = units / "taos-firewall.service"
    unit.write_text(unit_text)
    if mode is not None:
        unit.chmod(mode)
    try:
        return _run(
            tmp_path,
            ["log", "warn", "die", "check_install_dir_not_shared"],
            f'INSTALL_DIR="{inst}"\nTAOS_SYSTEMD_UNIT_DIRS="{units}"\n'
            "check_install_dir_not_shared\n",
        )
    finally:
        unit.chmod(0o644)


def test_install_dir_check_keeps_an_equals_sign_in_the_path(tmp_path):
    inst = tmp_path / "worker=prod"
    proc, _ = _shared_check(tmp_path, inst, f"[Service]\nExecStart={inst}/run\n")
    assert proc.returncode != 0, f"path with '=' not matched:\n{proc.stdout}"


def test_install_dir_check_catches_a_symlink_pointing_out_of_the_checkout(tmp_path):
    """The root unit runs <checkout>/.venv/bin/python, a link to /usr/bin/env:
    taos owns the link once the checkout is handed over and can repoint it."""
    inst = tmp_path / "opt-tinyagentos"
    (inst / ".venv" / "bin").mkdir(parents=True)
    (inst / ".venv" / "bin" / "python").symlink_to("/usr/bin/env")
    proc, _ = _shared_check(tmp_path, inst, f"[Service]\nExecStart={inst}/.venv/bin/python -m x\n")
    assert proc.returncode != 0, f"outward symlink in the checkout not caught:\n{proc.stdout}"


def test_install_dir_check_catches_an_alias_through_an_outward_symlink(tmp_path):
    inst = tmp_path / "opt-tinyagentos"
    (inst / "bin").mkdir(parents=True)
    (inst / "bin" / "python").symlink_to("/usr/bin/env")
    alias = tmp_path / "alias"
    alias.symlink_to(inst)
    proc, _ = _shared_check(tmp_path, inst, f"[Service]\nExecStart={alias}/bin/python\n")
    assert proc.returncode != 0, f"alias + outward symlink not caught:\n{proc.stdout}"


@pytest.mark.skipif(__import__("os").geteuid() == 0, reason="root reads a 0000 file")
def test_install_dir_check_refuses_when_a_unit_cannot_be_read(tmp_path):
    inst = tmp_path / "opt-tinyagentos"
    proc, _ = _shared_check(tmp_path, inst, f"[Service]\nExecStart={inst}/x\n", mode=0o000)
    assert proc.returncode != 0, f"unreadable unit treated as unshared:\n{proc.stdout}"
    assert "could not read" in proc.stderr, proc.stderr


@pytest.mark.parametrize("line", [
    "ExecStart=-@INST@/x", "ExecStartPre=+@INST@/x", "ExecStart=!@INST@/x",
    "ExecStart=!!@INST@/x", "ExecStart=@@INST@/x arg0", "EnvironmentFile=-@INST@/env",
    "ConditionPathExists=!@INST@/x", "ConditionPathExists=|@INST@/x",
])
def test_install_dir_check_sees_paths_behind_systemd_prefixes(tmp_path, line):
    proc, _ = _install_dir_check(tmp_path, f"[Service]\n{line}\n")
    assert proc.returncode != 0, f"{line!r} not matched:\n{proc.stdout}"


def test_install_dir_check_skips_a_missing_unit_folder(tmp_path):
    """Not every host has all three systemd folders; a missing one is not a
    read error and must not refuse an install whose checkout is unshared."""
    inst = tmp_path / "opt-tinyagentos"
    inst.mkdir()
    (inst / "README.md").write_text("x\n")
    units = tmp_path / "units"
    units.mkdir()
    (units / "other.service").write_text("[Service]\nExecStart=/usr/bin/true\n")
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "check_install_dir_not_shared"],
        f'INSTALL_DIR="{inst}"\nTAOS_SYSTEMD_UNIT_DIRS="{units} {tmp_path}/absent"\n'
        "check_install_dir_not_shared\n",
    )
    assert proc.returncode == 0, proc.stderr
