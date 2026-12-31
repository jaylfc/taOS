"""The little a screensaver shows of an agent beyond the activity answer
(tsk-ygd2aw): colour, mood and when it was last seen, its open question and its
current line. All only for agents that ``answer()`` shows, and only what this
person owns. Never a message between agents, a thread, memory or a file.
"""
from __future__ import annotations

import colorsys
import json
import logging
import re
from datetime import datetime, timezone

from tinyagentos.activity.feed import key
from tinyagentos.activity.view import People
from tinyagentos.agent_avatars import _avatar_slug
from tinyagentos.coding_live.agent_sessions import sessions_with_agents
from tinyagentos.device_agents import device_agents, name_is_anothers
from tinyagentos.routes.device_state import _CAP_LAST_RECAP, _CAP_NAME, _cap, _hue_for
from tinyagentos.text_repair import clean_text

logger = logging.getLogger(__name__)

_CAP_TITLE = 96
_LINE_ROWS = 20
_PENDING = 500  # the most the decision store gives, newest first
#: "running" and "idle" both mean only that it is there (device_agents._status),
#: so "working" is claimed only for a live coding session; whatever is unknown
#: counts as offline.
_MOODS = {"running": "idle", "idle": "idle", "paused": "paused", "frozen": "paused"}  # frozen: incus, paused

_SESSION_MOODS = {"working": "working", "waiting": "needs_you", "idle": "idle", "paused": "paused"}
#: The words of the Pi 4B's screensaver. A step is one of a fixed list
#: (coding_live.wire.KNOWN_ACTIVITIES), never something a session wrote.
_STEPS = {
    "command": "Running a command", "edit": "Editing a file", "read": "Reading", "web": "Searching the web",
    "helper": "Using a helper", "tool": "Using a tool", "thinking": "Thinking", "compacting": "Compacting its memory",
}
_TOOLS = {
    "claude": "Claude", "kilo": "Kilo", "grok": "Grok", "antigravity": "Antigravity", "hermes": "Hermes",
    "codex": "Codex", "cursor": "Cursor", "opencode": "OpenCode", "pi": "Pi", "command-code": "Command Code",
    "devin": "Devin", "muse-code": "Muse Code", "amp": "Amp", "copilot": "Copilot",
}


def _plain(text: str) -> str:
    """One line of plain text without control characters."""
    return " ".join("".join(c if c.isprintable() else " " if c.isspace() else "" for c in clean_text(text)).split())


def _colour(name: str) -> str:
    rgb = colorsys.hls_to_rgb(_hue_for(name) / 360, 0.65, 0.65)
    return "#" + "".join(f"{round(v * 255):02x}" for v in rgb)


async def devices_rows(request, owner_id: str, names: list[str]) -> dict[str, dict]:
    """The devices' own agent rows, by shown name, for the shown names only."""
    rows = {}
    for row in await device_agents(request, owner_id):
        name = _cap(str(row.get("name") or ""), _CAP_NAME)
        if name in names:
            rows[name] = row
    return rows


async def questions(state, who: People, owner_id: str, names: list[str]) -> dict[str, dict]:
    """The open question of each shown agent that is this person's own."""
    found: dict[str, dict] = {}
    pending = await state.decision_store.list(status="pending", user_id=owner_id, limit=_PENDING)
    for dec in reversed(pending):  # the oldest of an agent, by whichever of its names it asked
        if dec.get("user_id") != owner_id:
            continue
        name = who.name(key(dec.get("from_agent")))
        if name in names:
            found.setdefault(name, dec)
    return found


async def own_sessions(state, who: People, owner_id: str, rows: dict[str, dict]) -> dict[str, dict]:
    """The live coding session of each shown agent, by its name: only one that
    is surely its own and whose machine answers. With several nobody
    can say which one speaks for it, so there is none. A row can hold several
    registrations of one name: a session of one that is off never counts."""
    if not rows or getattr(getattr(state, "coding_live_store", None), "_db", None) is None:
        return {}
    try:
        sessions = await sessions_with_agents(state, owner_id)
    except Exception:  # an extra: the rest of the answer stands without it
        logger.warning("saver: the coding sessions cannot be read", exc_info=True)
        return {}
    found: dict[str, list[dict]] = {}
    for session in sessions:
        if session["online"] and session["agent_id"] and key(session["agent_id"]) not in who.off:
            for name, row in rows.items():
                if session["agent_id"] in (row.get("ids") or ()):
                    found.setdefault(name, []).append(session)
    return {name: own[0] for name, own in found.items() if len(own) == 1}


def agent_mood(name: str, row: dict | None, asking: dict[str, dict], sessions: dict[str, dict]) -> str:
    """Shared mood rule for screensaver nodes and GET /api/agents/working."""
    if name in asking:
        return "needs_you"
    session_mood = _SESSION_MOODS.get((sessions.get(name) or {}).get("state"))
    if session_mood:
        return session_mood
    return _MOODS.get(str((row or {}).get("status") or "").lower(), "offline")


def agent_nodes(names: list[str], rows: dict[str, dict], asking: dict[str, dict],
                sessions: dict[str, dict]) -> list[dict]:
    nodes = []
    for name in names:
        row = rows.get(name) or {}
        mood = agent_mood(name, row, asking, sessions)
        nodes.append({"id": f"agent:{name}", "kind": "agent", "name": name,
                      "colour": _colour(str(row.get("name") or name)), "mood": mood,
                      "activity_shown": True, "facts": [], "last": row.get("last_seen")})
    return nodes


async def owner_agent_moods(request, owner_id: str, *, is_admin: bool = False) -> list[dict]:
    """Each of *owner_id*'s agents with its current mood, reusing device_agents,
    questions, own_sessions, and agent_mood without leaking task or session text.

    Configured agents follow the same ownership boundary as GET /api/agents:
    resolve_agent_owner(request, name) must match owner_id (an admin also sees
    unowned configured agents where resolve_agent_owner returns None, never
    another person's). Outside agents are already exact-owner filtered. Full
    names are preserved without _cap so long names sharing a 48-char prefix stay
    distinct.
    """
    from tinyagentos.agent_directory import is_my_agent
    from tinyagentos.auth_context import resolve_agent_owner

    state = request.app.state
    configured_names = {
        str(a.get("name") or "")
        for a in (getattr(getattr(state, "config", None), "agents", None) or [])
        if isinstance(a, dict) and a.get("name")
    }
    raw_rows = await device_agents(request, owner_id)
    rows: dict[str, dict] = {}
    for row in raw_rows:
        name = str(row.get("name") or "")
        if not name or name in rows:
            continue
        if name in configured_names:
            agent_owner = await resolve_agent_owner(request, name)
            if not is_my_agent(agent_owner, owner_id, is_admin=is_admin):
                continue
        rows[name] = row
    names = list(rows.keys())
    if not names:
        return []
    who = People(owner_id)
    for name, row in rows.items():
        ids = [key(i) for i in (row.get("ids") or ()) if key(i)]
        primary = ids[0] if ids else key(name)
        for cid in ids:
            who.who[cid] = cid
            who.names[cid] = name
        if key(name):
            who.who.setdefault(key(name), primary)
            who.names.setdefault(primary, name)
    asking = (
        await questions(state, who, owner_id, names)
        if getattr(state, "decision_store", None) is not None
        else {}
    )
    # device_agents already matched pending decisions across all keys (including external display names) into row["attention"].
    for name, row in rows.items():
        if row.get("attention") and name not in asking:
            asking[name] = row
    sessions = await own_sessions(state, who, owner_id, rows)
    return [{"name": name, "mood": agent_mood(name, rows.get(name), asking, sessions)} for name in names]


def question_cards(asking: dict[str, dict], *, text: bool) -> list[dict]:
    cards = []
    for name, dec in asking.items():
        at = float(dec["created_at"])
        card = {"seq": int(at * 1000), "at": at, "node": f"agent:{name}", "kind": "asks"}
        if text:
            lines = str(dec.get("question") or "").strip().splitlines()
            card["text"] = _cap(_plain(lines[0] if lines else ""), _CAP_TITLE)
        cards.append(card)
    return cards


def work_cards(sessions: dict[str, dict], asking: dict[str, dict], *, text: bool) -> list[dict]:
    """What each agent does right now, or that it waits for its person. A card
    is there for as long as that is so; its time is when the step began."""
    cards = []
    for name, session in sessions.items():
        working = session["state"] == "working"
        since = (session["activity_since"] if working else None) or session["state_since"]
        if name in asking or not since or not (working or session["state"] == "waiting"):
            continue
        at = _time(since)
        card = {"seq": int(at * 1000), "at": at, "node": f"agent:{name}", "kind": "works" if working else "asks"}
        if text:
            card["text"] = _STEPS.get(session["activity"], "It is working") if working \
                else "It waits for you in the terminal"
            card["tool"] = _TOOLS.get(session["tool"], session["tool"])
            card["machine"] = _cap(_plain(session["machine"]), _CAP_NAME)
        cards.append(card)
    return cards


def _is_line(message: dict, name: str) -> str:
    """The text of a row that may be shown as *name*'s current line, else ""."""
    if message.get("from") != name or message.get("to") not in (name, "user"):
        return ""
    meta = message.get("metadata")
    if message.get("tool_calls") or message.get("tool_results") or (
            isinstance(meta, dict) and {"kind", "type", "event"} & meta.keys()):
        return ""
    text = str(message.get("message") or "").strip()
    if text.startswith(("{", "```", "<")):  # JSON that may be cut, or a tool's output
        return ""
    try:
        if isinstance(json.loads(text), (dict, list)):
            return ""
    except ValueError:
        pass
    return _cap(_plain(text), _CAP_LAST_RECAP)


def _time(value) -> float:
    """A stored time: a number, ISO text, or an archive's ``20261225T120000`` (UTC)."""
    if isinstance(value, (int, float)):
        return float(value)
    at = datetime.fromisoformat(value)
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp()


def _had_it_since(other: dict, archived_at, since: float) -> bool:
    """Whether another agent of the same name can have used it after *since*.

    A deployed one leaves the name only for the archive, and a deletion for good
    leaves no time, so its registration counts. Any other can take a name at any
    moment and keeps it until it is revoked.
    """
    if other.get("origin") == "taos-deployed":
        return max(_time(other["created_ts"]), _time(archived_at or 0)) >= since
    return not other.get("revoked_at") or _time(other["revoked_at"]) >= since


async def _made_at(state, row: dict) -> float | None:
    """From when on a row under this agent's name is its own, None when nobody can say.

    Only for a deployed agent: it gets its name at its registration, and only a
    restore can change it.
    An agent from outside can take over a name later, and nothing says when.
    While this one was archived, another agent can have had the name. The
    registry keeps the wanted name, without the number a second "ann" gets, so
    both count. Limit: an agent that runs under another name now is not counted,
    though a restore can have given it that name; nor is one registered earlier
    that a restore gave the name later and that was then deleted for good.
    """
    if row.get("outside") or not row.get("ids"):
        return None
    slug = _avatar_slug(row["name"])
    mine = {slug, re.sub(r"-\d+$", "", slug)}
    config = state.config
    live = {a.get("registry_canonical_id") for a in config.agents if isinstance(a, dict)}
    archived = {(e.get("original") or {}).get("registry_canonical_id"): e.get("archived_at")
                for e in config.archived_agents}
    try:
        since = _time((await state.agent_registry.get(row["ids"][0]))["created_ts"])
        for other in await state.agent_registry.list_all():
            names = {_avatar_slug(other.get("handle") or ""), _avatar_slug(other.get("display_name") or "")}
            if other["canonical_id"] not in live and mine & names \
                    and _had_it_since(other, archived.get(other["canonical_id"]), since):
                return None
    except (TypeError, KeyError, ValueError):
        return None
    return since


async def line_cards(state, owner_id: str, rows: dict[str, dict]) -> list[dict]:
    """The current line of each shown agent, or nothing at all.

    The message store keeps names only, no person. So there is no line while
    any admin other than this person exists (an admin can post to any agent
    under any sender name, and a reply to "user" does not say which person),
    none while another person has an agent named "user", and none for a name
    another person's agent has too. Limit: a row written by an admin who was
    later demoted or removed cannot be told apart.
    """
    cards: list[dict] = []
    others = any(u.get("is_admin") and u.get("id") != owner_id for u in state.auth.list_users())
    if others or await name_is_anothers(state, owner_id, "user"):
        return cards
    for name, row in rows.items():
        stored = str(row.get("name") or "")
        since = await _made_at(state, row)
        if since is None or await name_is_anothers(state, owner_id, stored):
            continue
        for message in await state.agent_messages.get_messages(stored, limit=_LINE_ROWS):
            at = message.get("timestamp") or 0
            text = _is_line(message, stored) if at >= since else ""
            if text:
                cards.append({"seq": int(at * 1000), "at": at, "node": f"agent:{name}", "kind": "says",
                              "text": text})
                break
    return cards
