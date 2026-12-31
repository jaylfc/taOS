"""Reconcile of shared-folder disk devices (Virtual NAS 2 of 5, N2).

One function compares the devices incus holds to the ones the share's members
ask for, and brings them in line, on every member change and at the start of
the controller. It touches only devices named ``nas-<number>`` and only on
containers from taOS's own records (amendment 6). A container that is off is
brought in line too, because an incus disk device is configuration and is read
when the container next starts.

The removal scan reads ``incus list --all-projects -f json`` ONCE and takes
every instance it finds, not only the ones the app_containers table records:
containers made before that table existed have no row, and a removed agent
must still lose the folder (review 2, defect 5). Only devices named
``nas-<this id>`` on names taOS made are ever touched.

Rights come only from ``SharedFolderManager.allows`` (binding 3). A container
whose agent belongs to another person, whose ``raw.idmap`` does not map the
container root to the taOS user, or whose member row says the owner took the
folder out by hand, does not get the device and loses one it has (bindings 2,
5 and amendments 1, 7, review 2 defects 6 and 7); the member list reports why.

Every failure a reconcile meets is returned and queued for the retry loop: a
refused ``device set`` (a change to read only), a removal that did not happen,
and an incus that does not answer (review 2, defect 2). The whole
decide-and-apply runs under one folder lock (defect 3), so a right taken away while an attach is on its way cannot come back.
"""
from __future__ import annotations

import logging

from tinyagentos import containers
from tinyagentos.shared_folder_attach import ShareContainersAttachDetach
from tinyagentos.shared_folder_containers import (
    SHARED_ROOT, AttachTarget, ShareContainerError, _list_instances,
)

logger = logging.getLogger(__name__)


class ShareContainersReconcile(ShareContainersAttachDetach):
    """The engine with reconcile added. One object, assembled in the chain."""

    async def reconcile_folder(self, folder_id: int) -> list[dict]:
        """Bring one folder's devices in line on every taOS container, off or on."""
        async with self._folder_lock(folder_id):
            return await self._reconcile_folder(folder_id)

    async def _reconcile_folder(self, folder_id: int) -> list[dict]:
        device = f"nas-{folder_id}"
        try:
            # asked first: without an answer nothing is decided and nothing taken away
            instances = await _list_instances(self._run)
            wanted = await self._wanted(folder_id)
        except ShareContainerError as exc:
            if not self._state.config.agents and not await self._state.app_containers.list():
                return []      # taOS made no container here: nothing can hold the folder
            self._queue(folder_id)
            return [{"container": None, "device": device, "status": "failed",
                     "error": exc.message}]
        holds = [i for i in instances if device in (i.get("devices") or {})
                 and (i.get("name") or "").startswith(containers.TAOS_CONTAINER_PREFIX)]
        if not wanted and not holds:
            return []
        folder = await self._mgr.get(folder_id) or {}
        path = f"{SHARED_ROOT}/{folder.get('binned_name') or folder.get('name')}"
        results: list[dict] = []
        # Containers that hold this device and may not: every instance incus
        # lists, only names taOS made, only this device (amendment 6, defect 5).
        rows = await self._state.app_containers.list()
        elsewhere = {r.get("backend_ref") for r in rows
                     if r.get("node") not in (None, "", "local")}
        for inst in holds:
            name = inst["name"]
            if name in wanted or name in elsewhere:
                continue
            still = await self._take_device(
                folder_id, AttachTarget(name, inst.get("project") or "default"))
            results.append({"container": name, "device": device,
                            "status": "failed" if still else "removed",
                            **({"error": still} if still else {})})
        for name, (target, readonly, source) in wanted.items():
            try:
                refused = await self._put_device(folder_id, target, source, path, readonly)
            except ShareContainerError as exc:      # incus fell silent on the way
                self._queue(folder_id)
                refused = exc.message
            results.append({"container": name, "device": device,
                            **({"status": "failed", "error": refused} if refused else
                               {"status": "attached", "read_only": readonly})})
        return results

    async def _wanted(self, folder_id: int) -> dict[str, tuple[AttachTarget, bool, str]]:
        """The containers that shall hold the folder: read only or not, and its place."""
        folder = await self._mgr.get(folder_id)
        wanted: dict[str, tuple[AttachTarget, bool, str]] = {}
        if folder is None or folder.get("binned_at") is not None:
            return wanted                     # gone or in the bin: every device goes
        for row in await self._mgr.members(folder_id):
            if row["member_type"] != "agent" or row.get("detached"):
                continue                      # detached: the owner's decision
            target, _reason = await self._container_for_agent(row["member_id"])
            if target is None:
                continue                      # no container, or another computer
            try:
                await self._require_same_owner(folder_id, row["member_id"])
                readonly = await self._readonly(row["member_id"], folder_id)
                await self._check_idmap(target)
                source = await self._source(folder_id)
            except ShareContainerError:
                continue                      # refused: it does not get the device
            wanted[target.name] = (target, readonly, source)
        return wanted

    async def reconcile_all(self) -> list[dict]:
        """Startup: every folder's devices in line. Never holds up the start."""
        results: list[dict] = []
        for folder in await self._mgr._rows():
            try:
                results += await self.reconcile_folder(folder["id"])
            except Exception:  # noqa: BLE001 - one folder must not stop the rest
                logger.exception("shared folder %s could not be reconciled", folder.get("id"))
        return results

    async def agent_changed(self, canonical_id: str) -> None:
        """The agent was suspended, revoked or made active: its folders follow.

        Never raises, the change of the agent stands. A folder that did not
        follow is tried again, and ``behind`` says so to the caller.
        """
        self._behind.discard(canonical_id)
        try:
            for folder in await self._mgr._rows():
                if await self._mgr.member_row(folder["id"], "agent", canonical_id) is None:
                    continue
                if any(r["status"] == "failed" for r in await self.reconcile_folder(folder["id"])):
                    self._behind.add(canonical_id)
        except Exception:  # noqa: BLE001 - said to the caller, the reason is in the log
            logger.exception("the shared folders of agent %s did not follow", canonical_id)
            self._behind.add(canonical_id)

    def behind(self, canonical_id: str) -> dict:
        """What an answer about this agent adds while its folders do not follow."""
        if canonical_id not in self._behind:
            return {}
        return {"shared_folders": "Not every shared folder followed in the agent's container. "
                                  "taOS tries again by itself."}

    async def attachment_state(self, folder_id: int, canonical_id: str) -> tuple[bool, str | None]:
        """What incus HAS for this member's container, and why it is not as it should be.

        ``(attached, reason)``. The device is read, never concluded: a folder
        that could not be taken out is still attached, with the reason; one that
        incus refused to change says "incus refused: <words>".
        """
        reason = await self.why_not(folder_id, canonical_id)
        try:
            target, why = await self._container_for_agent(canonical_id, live=False)
            present = target and await self._device(target, f"nas-{folder_id}")
        except ShareContainerError as exc:
            return False, reason or exc.message
        if not target:
            return False, reason or why or "no container"
        refused = self._failures.get((folder_id, target.name))
        if reason and present:
            return True, f"{reason}; it could not be taken out of the container yet, taOS tries again"
        if reason or refused:
            return bool(present), reason or f"incus refused: {refused}"
        return bool(present), None if present else "the device is not there"
