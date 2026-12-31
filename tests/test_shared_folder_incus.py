"""The incus part of N2, for real, not only with a stand-in (card 5).

These tests drive the REAL engine (``ShareContainersReconcile`` with the
default runner, the same ``tinyagentos.containers._run`` the controller uses)
against a live incus daemon. They prove what a stand-in cannot: that a plain
disk device (no shift) with the container's ``raw.idmap "both <taos uid> 0"``
makes a file written by container root land on the host as the taOS user and
never as uid 0, and that a file made outside can be changed inside (amendment
1). The engine's own decisions are exercised too: attach writable, demote to
view and the writing stops, remove and the device is gone.

A skip here would be a silent no-op, so with ``TAOS_REQUIRE_INCUS=1`` (set by
the shared-folder-incus job) every skip and every failure fails the run.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from tinyagentos.containers import _run as real_run
from tinyagentos.shared_folder_reconcile import ShareContainersReconcile

_HAS_INCUS = shutil.which("incus") is not None
_REQUIRE = os.environ.get("TAOS_REQUIRE_INCUS") == "1"


def _daemon_reachable() -> bool:
    if not _HAS_INCUS:
        return False
    try:
        return subprocess.run(["incus", "info"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=15).returncode == 0
    except Exception:
        return False


_DAEMON_OK = _daemon_reachable()


def _refuse() -> None:
    if _REQUIRE:
        raise RuntimeError("no reachable incus daemon while TAOS_REQUIRE_INCUS=1")


pytestmark = pytest.mark.skipif(
    not _HAS_INCUS and not _REQUIRE, reason="the incus binary is not installed")

CONTAINER = "taos-agent-nasproof"
SHARE_ID = 1
AGENT = "agent-nasproof"


def _engine(storage_dir: str, permission: str = "change") -> ShareContainersReconcile:
    """The real engine with the real runner; only what it reads outside incus is a stand-in.

    The rights and the rows come from here, finding the container, its mapping,
    the devices and what incus answers do not.
    """
    folder = {"id": SHARE_ID, "name": "nasproof", "disk_dir": "nasproof",
              "binned_name": None, "binned_at": None, "owner_type": "user", "owner_name": "admin"}
    row = {"member_type": "agent", "member_id": AGENT, "permission": permission,
           "subfolder": "", "owner": False, "is_owner": False, "detached": False}
    manager = AsyncMock()
    manager.storage_dir = storage_dir
    manager.allows.return_value = True
    manager.get.return_value = folder
    manager.member_row.return_value = row
    manager.members.return_value = [row]
    manager.directory.agent_id_for.return_value = AGENT
    manager.directory.person_of.return_value = "admin"
    state = MagicMock()
    state.config.agents = [{"name": "nasproof", "registry_canonical_id": AGENT}]
    state.app_containers.list = AsyncMock(return_value=[])
    state.agent_registry.get = AsyncMock(return_value={"status": "active",
                                                       "display_name": "nasproof"})
    return ShareContainersReconcile(manager, state)


async def _sh(*args):
    return await real_run(["incus", *args])


async def _wait_running():
    for _ in range(60):
        code, _out = await _sh("list", CONTAINER, "--format", "csv", "-c", "s")
        if code == 0 and "RUNNING" in _out.upper():
            return
        await asyncio.sleep(1)
    raise RuntimeError("the proof container never came up")


@pytest_asyncio.fixture
async def proof(tmp_path):
    """A real unprivileged container with the taOS mapping, torn down after.

    With TAOS_REQUIRE_INCUS=1 a launch failure is a failure, never a skip.
    """
    if not _HAS_INCUS:
        _refuse()
    if not _DAEMON_OK:
        _refuse()
    src = tmp_path / "shared-folders" / "nasproof"
    src.mkdir(parents=True)
    code, out = await _sh("launch", "images:debian/13", CONTAINER, "--vm=false")
    if code != 0:
        if _REQUIRE:
            raise RuntimeError(f"cannot launch the proof container: {out.strip()}")
        pytest.skip(f"cannot launch a proof container here: {out.strip()}")
    try:
        await _sh("config", "set", CONTAINER, "raw.idmap", f"both {os.getuid()} 0")
        await _sh("stop", CONTAINER, "--force")
        await _sh("start", CONTAINER)
        await _wait_running()
        yield src
    finally:
        await _sh("stop", CONTAINER, "--force")
        await _sh("delete", CONTAINER)


class _Person:
    kind, id = "person", "admin"


@pytest.mark.asyncio
async def test_the_engine_attaches_and_the_mapping_holds(proof):
    """Attach writable through the engine; root inside writes as the taOS uid."""
    engine = _engine(storage_dir=str(proof.parent))
    answer = await engine.attach(_Person(), SHARE_ID, "nasproof")
    assert answer["status"] == "attached" and answer["read_only"] is False
    device = proof / "by-root.txt"
    code, out = await _sh("exec", CONTAINER, "--", "sh", "-c",
                          f"echo proof > {answer['path']}/by-root.txt")
    assert code == 0, out
    assert device.exists(), "the file never reached the host"
    assert device.stat().st_uid == os.getuid(), (
        f"root inside wrote as uid {device.stat().st_uid} outside, "
        f"not the taOS uid {os.getuid()}")
    assert device.stat().st_uid != 0, "host root appeared: the mapping is wrong"


@pytest.mark.asyncio
async def test_file_made_outside_can_be_changed_inside(proof):
    engine = _engine(storage_dir=str(proof.parent))
    answer = await engine.attach(_Person(), SHARE_ID, "nasproof")
    outside = proof / "by-outside.txt"
    outside.write_text("before")
    code, out = await _sh("exec", CONTAINER, "--", "sh", "-c",
                          f"echo after > {answer['path']}/by-outside.txt")
    assert code == 0, out
    assert outside.read_text() == "after\n", "the container could not change the outside file"


@pytest.mark.asyncio
async def test_demote_to_view_stops_the_writing_and_remove_takes_it_out(proof):
    """Review 2: the devices follow the rights. Writable, then read only, then
    gone; the writing stops the moment the rights do."""
    engine = _engine(storage_dir=str(proof.parent), permission="change")
    answer = await engine.attach(_Person(), SHARE_ID, "nasproof")
    path = answer["path"]
    code, _out = await _sh("exec", CONTAINER, "--", "sh", "-c", f"echo one > {path}/w.txt")
    assert code == 0, "the writable device does not write"
    # demote: the member row says view only, the reconcile does the rest
    engine._mgr.member_row.return_value["permission"] = "view"
    done = await engine.reconcile_folder(SHARE_ID)
    assert done == [{"container": CONTAINER, "device": f"nas-{SHARE_ID}",
                     "status": "attached", "read_only": True}]
    code, _out = await _sh("exec", CONTAINER, "--", "sh", "-c", f"echo two > {path}/w2.txt")
    assert code != 0, "a read-only member still writes inside"
    # remove: the device is gone, the share no longer appears
    result = await engine.detach(_Person(), SHARE_ID, "nasproof")
    assert result["status"] == "detached"
    code, _out = await _sh("exec", CONTAINER, "--", "sh", "-c", f"test -e {path}/w.txt")
    assert code != 0, "the share is still inside after the detach"
