"""People of a shared note: names beside ids, and what each may do."""

from __future__ import annotations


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
    names = names_of(auth)
    access = "owner" if user.is_admin else await store.member_permission(
        doc["id"], "user", user.user_id, doc["owner_user_id"]
    )
    return {
        **doc,
        "access": access,
        "entries": with_names(doc["entries"], names, "author", "author_name"),
        "members": with_names(doc["members"], names, "member_id", "name"),
    }


def person_id(auth, who: str) -> str | None:
    """The user id of a person named by id, username or email."""
    who = who.strip()
    if not who:
        return None
    record = auth.get_user_by_id(who) or auth.find_user(who) or auth.find_user_by_email(who)
    return record.get("id") if record else None
