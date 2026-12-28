"""Writes the controller's record of a container when taOS creates it."""
from __future__ import annotations

from tinyagentos.coding_live.containers import end_container, key_fingerprint


def recorder(store, pairing, app_state):
    """The hook for ``containers.set_creation_recorder``."""

    async def record(name: str, remote: str | None, project: str, instance_uuid: str) -> None:
        node, owner, fingerprint = remote or "local", "", ""
        if remote:
            key = await pairing.get_signing_key(remote)
            if key is not None:
                owner, fingerprint = await pairing.paired_by(remote), key_fingerprint(key)
        # A re-made name is another container: the old record goes, and with
        # it any credential it had.
        async with store.record_lock:
            olds = [r["id"] for r in await store.list(node=node, runtime="lxc")
                    if (r["project"], r["backend_ref"]) == (project, name)]
            # The new one first: a write that fails then loses neither.
            await store.create(name=name, runtime="lxc", node=node, backend_ref=name,
                               project=project, instance_uuid=instance_uuid, created_by="user",
                               owner_id=owner, pairing_fp=fingerprint)
            for old in olds:
                await store.delete(old)
                await end_container(app_state, old)

    return record
