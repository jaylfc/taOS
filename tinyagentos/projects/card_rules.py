"""Who may move a card on a project board that somebody else holds or wrote."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse


def overrides_card_holder(request: Request, project: dict, actor_id: str) -> bool:
    """True for the project lead, the project owner and a session admin.

    The lead (``lead_member_id``) is typically an AGENT registry id, so an
    admin/owner session caller (a USER id) can never equal it: all three are
    checked (issue #2191).
    """
    return (
        project.get("lead_member_id") == actor_id
        or project.get("user_id") == actor_id
        or bool(getattr(request.state, "is_admin", False))
    )


def refuse_reopen(
    request: Request, project: dict, card: dict, actor_id: str, reopened_by: str,
) -> JSONResponse | None:
    """The refusal for reopening *card*, or None when the caller may.

    The rule of closing a card: whoever held it when it was closed (closing
    keeps the claim), the author of a card nobody held, or an override.
    """
    if overrides_card_holder(request, project, actor_id):
        return None
    holder = card.get("claimed_by")
    if holder:
        if holder == reopened_by:
            return None
        return JSONResponse({"error": "not claimed by you"}, status_code=409)
    if card.get("created_by") == reopened_by:
        return None
    return JSONResponse(
        {"error": "only the card's author, the project lead, owner or an admin may reopen an unclaimed card"},
        status_code=403,
    )
