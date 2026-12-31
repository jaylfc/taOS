"""Attach and detach of a shared folder disk device (Virtual NAS 2 of 5, N2).

Attach adds one plain incus disk device named ``nas-<folder id>``; detach
removes it. Both are for the owner of the share or an admin, found by the taOS
record and its own project, never by a name from the caller. Rights come only
from ``SharedFolderManager.allows`` (binding 3). A denied or failed detach is
loud: the right counts as still there, the owner sees it, the controller tries
again, and nothing is reported "removed" before incus says the device is gone
(binding 4).

Attach is IDEMPOTENT (review 2, defect 7): a member change already attaches
the folder, so an attach afterwards brings the device in line instead of
failing "already exists". A detach is the owner's decision to keep the folder
out: it is recorded in the member row (``detached``), and the reconcile never
brings the device back while that stands. An attach clears it again.

One folder lock guards the whole "read the rights and bring the devices in
line" (review 2, defect 3), so a right taken away while an attach is on its
way cannot come back.
"""
from __future__ import annotations

import asyncio
import logging

from tinyagentos.shared_folder_containers import SHARED_ROOT, ShareContainerError, ShareContainersBase

logger = logging.getLogger(__name__)


class ShareContainersAttachDetach(ShareContainersBase):
    """The engine with attach and detach. One object, assembled in the chain."""

    async def attach(self, member, folder_id: int, agent_ref: str) -> dict:
        if not await self._mgr.allows(member, folder_id, "manage"):
            raise ShareContainerError(
                "only the owner of the share or an admin can attach it", code=403)
        async with self._folder_lock(folder_id):
            return await self._attach(member, folder_id, agent_ref)

    async def _attach(self, member, folder_id: int, agent_ref: str) -> dict:
        target = await self.resolve(folder_id, agent_ref)
        readonly = await self._readonly(target.canonical_id, folder_id)
        source = await self._source(folder_id)      # resolved again, right before
        await self._check_idmap(target)
        # The owner attaching by hand is asking for it back: the detach record
        # clears (review 2, defect 7).
        await self._mgr.set_detached(folder_id, "agent", target.canonical_id, False)
        folder = await self._mgr.get(folder_id)
        name = folder["binned_name"] or folder["name"]
        path = f"{SHARED_ROOT}/{name}"
        refused = await self._put_device(folder_id, target, source, path, readonly)
        if refused:
            # Binding 6: a restricted project that refuses the disk device is
            # reported with incus's exact words, never swallowed.
            raise ShareContainerError(
                f"incus refused the share device on {target.name}: {refused}", code=502)
        answer = {"status": "attached", "container": target.name, "device": f"nas-{folder_id}",
                  "path": path, "read_only": readonly}
        if readonly:
            answer["note"] = ("read only inside the container; a change in one folder "
                              "writes through the API, and nowhere else")
        return answer

    async def detach(self, member, folder_id: int, agent_ref: str) -> dict:
        if not await self._mgr.allows(member, folder_id, "manage"):
            raise ShareContainerError(
                "only the owner of the share or an admin can detach it", code=403)
        async with self._folder_lock(folder_id):
            return await self._detach(member, folder_id, agent_ref)

    async def _detach(self, member, folder_id: int, agent_ref: str) -> dict:
        target = await self.resolve(folder_id, agent_ref)
        # The owner's decision to keep it out is recorded BEFORE the removal, so
        # a failed removal (queued for retry) still never gets brought back by a
        # later reconcile (review 2, defect 7).
        await self._mgr.set_detached(folder_id, "agent", target.canonical_id, True)
        still = await self._take_device(folder_id, target)
        if still:
            # Binding 4: loud, and the right counts as still there until incus
            # says the device is gone.
            raise ShareContainerError(
                f"the share device on {target.name} could not be removed: {still}", code=502)
        return {"status": "detached", "container": target.name, "device": f"nas-{folder_id}"}

    async def retry_failed(self) -> list[dict]:
        """Try the folders again that are not in line.

        It is the whole reconcile, not the old order repeated: a folder that was
        given back in the meantime stays, a refused "view only" is asked for again.
        """
        results: list[dict] = []
        self._retrying = True
        try:
            for folder_id in sorted(self._retry):
                try:
                    done = await self.reconcile_folder(folder_id)
                except Exception:  # noqa: BLE001 - one folder must not stop the rest
                    logger.exception("shared folder %s could not be brought in line", folder_id)
                    continue
                if not any(row["status"] == "failed" for row in done):
                    self._retry.discard(folder_id)
                results += done
        finally:
            self._retrying = False
        return results

    async def retry_loop(self, delays: tuple = (5, 30, 120), later: float = 600) -> None:
        """Bring back in line what incus refused: 5 s after a failure, then 30 s,
        2 min, and every 10 min. Idle it waits for the next failure and uses no
        time. Shutdown cancels it; after a restart ``reconcile_all`` does the work.
        """
        step = 0
        while True:
            if not self._retry:
                step = 0
                await self._wake.wait()
            self._wake.clear()
            delay = delays[step] if step < len(delays) else later
            try:
                await asyncio.wait_for(self._wake.wait(), delay)
                step = 0          # a new failure: soon again, not in ten minutes
                await asyncio.sleep(delays[0] if delays else later)
            except asyncio.TimeoutError:
                step += 1
            await self.retry_failed()
