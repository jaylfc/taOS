"""A shared folder inside a container taOS made (Virtual NAS 2 of 5, N2).

Attaches a shared folder into an agent container as a plain incus disk device
named from the share's id. Every decision of WHO may do WHAT comes from
``SharedFolderManager.allows`` (N1's one function); nothing here adds a second
rule. The source path is resolved from the share's id only, again right before
the attach, and refused when the share's own directory is a link.

Mapping (binding 5, as amended): a PLAIN disk device, no ``shift``, no change
to any idmap. Agent containers already carry ``raw.idmap "both <taos uid> 0"``
so container root is the taOS user on the host. Before the attach the
container's ``raw.idmap`` is read and compared WHOLE LINE; a container without
exactly that line, or with ``security.privileged=true``, is refused with a
clear sentence, never changed and never by a restart, because a plain device on
such a container would let container root write to the host as uid 0.

One asyncio lock per FOLDER guards "read the rights and bring the devices in
line" for attach, detach and reconcile (review 2, defect 3), so a right taken
away while an attach is on its way cannot come back. The per-container lock
stays inside it.

Reconcile lives in :mod:`tinyagentos.shared_folder_reconcile`, which extends
this class; the two are one object, ``ShareContainers``, assembled in
:func:`build_share_containers`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from tinyagentos import containers
from tinyagentos.agent_names import containers_of_others
from tinyagentos.shared_folder_directory import Member

logger = logging.getLogger(__name__)

#: Inside the container a share appears at /shared/<name>; the device is
#: always named nas-<folder id>, a number, never a string from a caller.
SHARED_ROOT = "/shared"


class ShareContainerError(Exception):
    """A refusal or a failure. ``message`` is the clear sentence for the caller."""

    def __init__(self, message: str, *, code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class AttachTarget:
    """The container a share would be attached to, found by the taOS record."""

    name: str          # incus instance name
    project: str       # the container's own project
    status: str = ""   # incus's own word: Running, Stopped, ...
    canonical_id: str = ""
    config: dict = field(default_factory=dict)  # with what its profiles add


async def _real_run(cmd: list[str], timeout: int = 120) -> tuple[int, str]:
    return await containers._run(cmd, timeout=timeout)


async def _list_instances(run) -> list[dict]:
    """Every incus instance in one read: name, project, status, config, devices.

    A computer without incus has no containers. An incus that is there and does
    not answer is an ERROR: "I could not look" must never read as "it is gone".
    """
    try:
        code, out = await run(["incus", "list", "--all-projects", "-f", "json"])
        instances = json.loads(out) if code == 0 else None
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError, asyncio.TimeoutError) as exc:
        instances, out = None, str(exc)
    if not isinstance(instances, list):
        raise ShareContainerError(f"incus does not answer: {str(out).strip()[:200]}", code=502)
    return [inst for inst in instances if isinstance(inst, dict)]


class ShareContainersBase:
    """Attach, detach and the helpers reconcile builds on.

    *runner* is the incus seam: ``async (cmd, timeout) -> (code, output)``. It
    defaults to :func:`tinyagentos.containers._run`; tests inject a stand-in so
    the whole engine runs without a daemon. *taos_uid* is the host uid the
    container's raw.idmap must map container root to; it defaults to the uid of
    this (controller) process, the taOS user.
    """

    def __init__(self, manager, state, *, runner=None, taos_uid: int | None = None):
        self._mgr = manager
        self._state = state
        self._run = runner or _real_run
        self._taos_uid = os.getuid() if taos_uid is None else taos_uid
        self._locks: dict[str, asyncio.Lock] = {}
        #: Folders whose devices are not in line yet; the controller tries again
        #: (binding 4) and ``_wake`` tells the loop that a new one is waiting.
        self._retry: set[int] = set()
        self._wake = asyncio.Event()
        self._retrying = False
        #: What incus refused per (folder, container), for the member list
        #: (review 2, defect 8: "incus refused: <words>").
        self._failures: dict[tuple[int, str], str] = {}
        #: Agents whose folders did not follow the last change of their status.
        self._behind: set[str] = set()

    # -- per-folder lock (review 2, defect 3): one around deciding ---------
    def _folder_lock(self, folder_id: int) -> asyncio.Lock:
        lock = self._locks.get(f"folder-{folder_id}")
        if lock is None:
            lock = self._locks[f"folder-{folder_id}"] = asyncio.Lock()
        return lock

    # -- per-container lock (amendment 6), held inside the folder lock -----
    def _lock(self, name: str) -> asyncio.Lock:
        lock = self._locks.get(name)
        if lock is None:
            lock = self._locks[name] = asyncio.Lock()
        return lock

    # -- resolution (binding 2, card 5) -----------------------------------
    def _own_container(self, canonical_id: str, present) -> tuple[str | None, str | None]:
        """Which of the containers *present* is this agent's, or why none is.

        Only the name taOS gave the agent in its own list counts: it is unique.
        The display name does not, anybody who owns an agent may change it to
        another agent's. An old name (taos-<name>) can fit two agents; then
        neither gets it.
        """
        names: dict[str, str | None] = {}
        for agent in self._state.config.agents:
            if agent.get("name"):
                names[agent["name"]] = agent.get("registry_canonical_id")

        def first(name: str) -> str | None:
            return next((n for n in containers.candidate_agent_container_names(name)
                         if n in present), None)

        mine = next((n for n, cid in names.items() if cid == canonical_id), None)
        found = first(mine) if mine else None
        if found is None:
            return None, "that agent has no container on this computer"
        kept = containers_of_others(self._state.config, mine, live=False)
        if found in kept or any(first(n) == found for n in names if n != mine):
            return None, f"more than one agent could mean the container {found}"
        return found, None

    async def _record(self, canonical_id: str) -> dict | None:
        try:
            return await self._state.agent_registry.get(canonical_id)
        except RuntimeError as exc:   # not started: "not known yet", never "no such agent"
            raise ShareContainerError("the agent records are not ready yet", code=503) from exc

    async def _container_for_agent(self, canonical_id: str, *, live: bool = True,
                                   ) -> tuple[AttachTarget | None, str | None]:
        """The agent's container from the taOS record, or ``(None, reason)``.

        Found by the record and its own project, never by a name from a caller.
        A container on another computer is not possible yet (card 5). With
        ``live=False`` also that of an agent whose access has ended, to see what
        is still in it.
        """
        record = await self._record(canonical_id)
        if live and (record is None or record.get("status") != "active"):
            return None, "that agent has no live taOS record"
        # one read answers all of it: with two, a moment without an answer in
        # between would look like an agent that has no container
        by_name: dict[str, list[dict]] = {}
        for inst in await _list_instances(self._run):
            by_name.setdefault(inst.get("name") or "", []).append(inst)
        found, reason = self._own_container(canonical_id, by_name)
        if found is None:
            return None, reason
        rows = [r for r in await self._state.app_containers.list()
                if r.get("backend_ref") == found]
        if any(r.get("node") not in (None, "", "local") for r in rows):
            return None, "a container on another computer is not possible yet"
        if len(by_name[found]) > 1:
            return None, f"more than one container is called {found}"
        inst = by_name[found][0]
        return AttachTarget(found, inst.get("project") or "default",
                            inst.get("status") or "", canonical_id,
                            inst.get("expanded_config") or inst.get("config") or {}), None

    async def resolve(self, folder_id: int, agent_ref: str) -> AttachTarget:
        """The target container for *agent_ref*, or a refusal (binding 2, 7).

        The container is found by the taOS record and its own project, never by
        a name from the caller; another person's agent is refused.
        """
        canonical_id = await self._mgr.directory.agent_id_for(agent_ref)
        if canonical_id is None:
            raise ShareContainerError(f"no agent '{agent_ref}'", code=404)
        target, reason = await self._container_for_agent(canonical_id)
        if target is None:
            raise ShareContainerError(reason or "no container", code=409)
        await self._require_same_owner(folder_id, canonical_id)
        return target

    # -- ownership (binding 2, amendment 7): caller-independent ------------
    async def owner_person(self, folder_id: int) -> str | None:
        """The person a folder belongs to: its owner column, else its owner row."""
        folder = await self._mgr.get(folder_id)
        if folder is None:
            return None
        if folder.get("owner_type") == "user" and folder.get("owner_name"):
            return folder["owner_name"]
        for row in await self._mgr.members(folder_id):
            if row["member_type"] == "person" and row["owner"]:
                return row["member_id"]
        return None

    async def _require_same_owner(self, folder_id: int, canonical_id: str) -> None:
        """Only the share owner's own agents are attached into.

        The check is caller-independent, so reconcile holds it too: a container
        whose agent belongs to another person is refused, never attached into.
        """
        agent_owner = await self._mgr.directory.person_of(canonical_id)
        share_owner = await self.owner_person(folder_id)
        if not agent_owner:
            raise ShareContainerError(
                "the owner of that agent is not known, so its container is not attached",
                code=403)
        if share_owner and agent_owner != share_owner:
            raise ShareContainerError(
                "that agent belongs to another person, so its container is not attached",
                code=403)

    async def why_not(self, folder_id: int, canonical_id: str) -> str:
        """Why an agent member's container does not carry this share, or "" when
        it is eligible. The member list shows this so the owner sees the refusal.
        """
        agent_owner = await self._mgr.directory.person_of(canonical_id)
        share_owner = await self.owner_person(folder_id)
        if not agent_owner:
            return "the owner of that agent is not known"
        if share_owner and agent_owner != share_owner:
            return "that agent belongs to another person"
        row = await self._mgr.member_row(folder_id, "agent", canonical_id)
        if row is not None and row.get("detached"):
            return "taken out by hand; attach it again to bring it back"
        try:
            target, reason = await self._container_for_agent(canonical_id)
            if target is None:
                return reason or "no container"
            await self._check_idmap(target)
            await self._source(folder_id)
        except ShareContainerError as exc:
            return exc.message
        return ""

    # -- source path (binding 1, amendment 3) -----------------------------
    async def _source(self, folder_id: int) -> str:
        folder = await self._mgr.get(folder_id)
        if folder is None:
            raise ShareContainerError("no such shared folder", code=404)
        # The storage directory itself may sit behind a link the admin chose;
        # resolve it once, then check the share's OWN directory below it.
        root = Path(self._mgr.storage_dir).resolve()
        share = root / folder["disk_dir"]
        if share.is_symlink():
            # A share whose own directory is a link lives on another drive: N3.
            raise ShareContainerError(
                "this share lives on another drive, which is not possible yet", code=409)
        if not share.is_dir():
            raise ShareContainerError("the share's directory is not there", code=409)
        return str(share)

    # -- mapping pre-check (amendment 1, review 2 defect 6) ---------------
    async def _check_idmap(self, target: AttachTarget) -> None:
        """The container maps its root to the taOS user and is not privileged.

        ``raw.idmap`` is compared WHOLE LINE: "both <uid> 01" or "both <uid>
        0-5" must not pass for "both <uid> 0". What a profile sets counts too.
        """
        want = f"both {self._taos_uid} 0"
        if str(target.config.get("security.privileged", "")).lower() == "true":
            raise ShareContainerError(
                f"container {target.name} is privileged, so a plain share "
                f"device there would run as host root; it is not attached",
                code=409)
        got_lines = [line.strip() for line in str(target.config.get("raw.idmap", "")).splitlines()]
        if want not in got_lines:
            got = got_lines[0] if got_lines else "unset"
            raise ShareContainerError(
                f"container {target.name} does not map its root to the taOS user "
                f"(raw.idmap is {got}, expected '{want}'); a plain share "
                f"device there would let container root write to the host as uid 0, "
                f"so it is not attached", code=409)

    # -- rights (binding 3): only allows(), no second rule ----------------
    async def _readonly(self, canonical_id: str, folder_id: int) -> bool:
        agent = Member("agent", canonical_id)
        if not await self._mgr.allows(agent, folder_id, "view"):
            raise ShareContainerError("that agent is not a member of the share", code=400)
        row = await self._mgr.member_row(folder_id, "agent", canonical_id)
        # A full changer (change, no sub-folder) gets a writable device. A
        # one-folder changer (change inside one sub-folder) gets the share read
        # only and writes through the API (amendment 2): no second device, so no
        # link-swap attack. The decision comes from N1's one function, allows(),
        # asked about the member's own row, never a second rule of this module.
        if row is None or row["permission"] != "change":
            return True
        from tinyagentos.shared_folder_files import split_path
        return bool(split_path(row["subfolder"] or ""))

    # -- incus device helpers ---------------------------------------------
    async def _change(self, cmd: list[str]) -> tuple[int, str]:
        """A command that changes a device. No answer counts as refused, never as done."""
        try:
            return await self._run(cmd)
        except asyncio.TimeoutError:
            return 1, "incus did not answer in time"
        except OSError as exc:
            return 1, str(exc) or "incus could not be started"

    async def _device(self, target: AttachTarget, device: str) -> dict | None:
        """One device's config, or None when incus says it is not there.

        An incus that does not answer raises: that is not "not there".
        """
        for inst in await _list_instances(self._run):
            if inst.get("name") == target.name and (inst.get("project") or "default") == target.project:
                dev = (inst.get("devices") or {}).get(device)
                if not isinstance(dev, dict):
                    return None
                return {
                    "source": dev.get("source", ""),
                    "path": dev.get("path", ""),
                    "readonly": str(dev.get("readonly", "false")).lower() == "true",
                }
        return None

    async def _put_device(self, folder_id: int, target: AttachTarget, source: str,
                          path: str, readonly: bool) -> str | None:
        """Add the device or bring it in line. Returns incus's words when it refused."""
        device = f"nas-{folder_id}"
        async with self._lock(target.name):
            present = await self._device(target, device)
            if present == {"source": source, "path": path, "readonly": readonly}:
                code, out = 0, ""
            else:
                verb = ["add", target.name, device, "disk"] if present is None \
                    else ["set", target.name, device]
                code, out = await self._change([
                    "incus", "config", "device", *verb, f"source={source}", f"path={path}",
                    f"readonly={'true' if readonly else 'false'}", "--project", target.project])
        if code == 0:
            self._failures.pop((folder_id, target.name), None)
            return None
        words = out.strip() or "no reason given"
        self._failures[(folder_id, target.name)] = words
        self._queue(folder_id)
        return words

    async def _take_device(self, folder_id: int, target: AttachTarget) -> str | None:
        """Take the device out. Returns why it may still be there."""
        device = f"nas-{folder_id}"
        async with self._lock(target.name):
            _code, out = await self._change(["incus", "config", "device", "remove",
                                             target.name, device, "--project", target.project])
        if await self._confirm_gone(target, device):
            self._failures.pop((folder_id, target.name), None)
            return None
        self._queue(folder_id)
        return out.strip() or "it is still there"

    def _queue(self, folder_id: int) -> None:
        """This folder's devices are not in line: the controller tries again."""
        self._retry.add(folder_id)
        if not self._retrying:
            self._wake.set()

    async def _confirm_gone(self, target: AttachTarget, device: str, tries: int = 5) -> bool:
        """Binding 4: never report removed before incus says the device is gone."""
        for turn in range(tries):
            if turn:
                await asyncio.sleep(0.2)
            try:
                if await self._device(target, device) is None:
                    return True
            except ShareContainerError:
                return False      # no answer is not an answer
        return False


def build_share_containers(manager, state, **kwargs):
    """The full engine: resolution + guards, then attach/detach, then reconcile."""
    from tinyagentos.shared_folder_reconcile import ShareContainersReconcile

    async def access_changed(canonical_id: str) -> None:
        await state.share_containers.agent_changed(canonical_id)

    state.agent_registry.on_status_change = access_changed
    return ShareContainersReconcile(manager, state, **kwargs)