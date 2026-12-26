"""Whether a computer account may have (or keep) a screensaver key.

Asked when a key is made and again at every request made with it, so revoke,
block, unregister, opt-out, unlink, account removal and the switch each end a
running key at the next request with no hook in any of those places. It only
reads: it never links anybody and never asks the owner anything.
"""
from __future__ import annotations


async def node_is_live(state, node_did: str) -> bool:
    """The node's pairing key is still the one in *node_did*, and it is a worker's."""
    from tinyagentos.routes.cluster_sso_node import node_did_for

    parts = node_did.split(":")
    if len(parts) != 3:
        return False
    key = await state.cluster_pairing.get_signing_key(parts[1])  # None when revoked or blocked
    if key is None or node_did_for(parts[1], key) != node_did:
        return False
    return await state.cluster_pairing.get_kind(parts[1]) == "worker"


async def person_refusal(state, node_did: str, local_uid: int, user_id: str) -> str | None:
    """The refusal code for a linked person, or None when all still stands."""
    user = state.auth.get_user_by_id(user_id)
    if not user or user.get("pending"):
        return "unlinked"
    if not await state.sso.is_device_approved(user_id=user_id, node_did=node_did):
        return "not_opted_in"
    row = await state.sso.get_saver(node_did=node_did, local_uid=local_uid, user_id=user_id)
    if row is not None and row.get("shown") != 1:
        return "switched_off"
    return None
