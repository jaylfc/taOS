"""People of a shared note: names beside ids, and what each may do."""

from __future__ import annotations

import asyncio


def names_of(auth) -> dict[str, str]:
    """What to call each person of this controller, by user id."""
    return {
        u["id"]: u.get("full_name") or u.get("username") or u["id"]
        for u in auth.list_users()
        if u.get("id")
    }


def with_names(rows: list[dict], names: dict[str, str], id_key: str, name_key: str) -> list[dict]:
    """Rows keep their ids and get a name beside them; an agent's id is its name."""
    return [{**row, name_key: names.get(row.get(id_key) or "", row.get(id_key) or "")} for row in rows]


async def doc_for(store, doc: dict, user, auth) -> dict:
    """The doc as *user* sees it: names beside ids, and what they may do with it."""
    names = await asyncio.to_thread(names_of, auth)
    access = "owner" if user.is_admin else await store.member_permission(
        doc["id"], "user", user.user_id, doc["owner_user_id"]
    )
    return {
        **doc,
        "access": access,
        "entries": with_names(doc["entries"], names, "author", "author_name"),
        "members": with_names(doc["members"], names, "member_id", "name"),
    }


class PersonNotClear(Exception):
    """The name fits nobody here, or more than one person."""

    def __init__(self, text: str, status: int) -> None:
        super().__init__(text)
        self.status = status


def person_id(auth, who: str) -> str:
    """The user id of a person named by id, username or email."""
    who = who.strip()
    record = (auth.get_user_by_id(who) or auth.find_user(who)) if who else None
    if record:
        return record["id"]
    same_email = [u["id"] for u in auth.list_users() if who and (u.get("email") or "").lower() == who.lower()]
    if not same_email:
        raise PersonNotClear("person not found", 404)
    if len(same_email) > 1:
        raise PersonNotClear("more than one person has this email; use the username", 409)
    return same_email[0]
