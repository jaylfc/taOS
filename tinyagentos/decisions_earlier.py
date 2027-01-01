"""Unified read-only history of decided decisions and access requests (tsk-mz5jwk).

Combines answered/withdrawn decisions (including device pairing), decided scope
requests, and decided joining (auth) requests into one newest-first,
cursor-paged list without mutating any store.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import math
from typing import Any

from fastapi import HTTPException, Request

from tinyagentos.auth_context import CurrentUser
from tinyagentos.notification_labels import with_asker_names

_DECISION_OUTCOME_REFUSED = frozenset({"deny", "denied", "refuse", "refused", "reject", "rejected", "no"})

# Shared plain-word scope labels so server ?q= search matches the exact words
# people see in the Decisions UI (kept in parity with ProjectsApp/invite/presets.ts
# and desktop/src/apps/decisions/EarlierDetail.tsx).
SCOPE_PLAIN_LABELS: dict[str, str] = {
    "files_read": "Read files",
    "files_write": "Add and change files",
    "canvas_read": "See the canvas",
    "canvas_write": "Draw on the canvas",
    "project_tasks": "See and work on tasks",
    "project_tasks_create": "Add new tasks",
    "project_members_read": "See project members",
    "project_notes_read": "Read project notes",
    "project_notes_write": "Change project notes",
    "a2a_send": "Send messages",
    "a2a_receive": "Receive messages",
    "chat_session": "Chat session",
    "memory_read": "Read memory",
    "memory_write": "Write memory",
    "decisions_read": "Read decisions",
    "decisions_write": "Ask you for decisions",
    "notifications_write": "Send notifications",
    "cluster_read": "View cluster",
    "secrets_read_own": "Read own secrets",
    "registry_feeds_read": "Read registry feeds",
    "observatory_control": "Observatory control",
    "gpu_render": "GPU rendering",
}


def plain_scope_label(scope: str) -> str:
    return SCOPE_PLAIN_LABELS.get(scope) or scope.replace("_", " ")


def _iso_to_epoch(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if not value or not isinstance(value, str):
        return 0.0
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def encode_cursor(decided_at: float, kind: str, item_id: str) -> str:
    raw = json.dumps([decided_at, kind, item_id], separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(token: str) -> tuple[float, str, str]:
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
        if (
            not isinstance(parsed, list)
            or len(parsed) != 3
            or isinstance(parsed[0], bool)
            or not isinstance(parsed[0], (int, float))
            or not math.isfinite(parsed[0])
            or not isinstance(parsed[1], str)
            or not isinstance(parsed[2], str)
        ):
            raise ValueError("bad shape")
        return float(parsed[0]), parsed[1], parsed[2]
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid cursor") from exc


def _sort_key(row: dict[str, Any]) -> tuple[float, str, str]:
    return (-float(row["decided_at"]), str(row["kind"]), str(row["id"]))


def _answer_label(decision: dict[str, Any]) -> str:
    ans = decision.get("answer")
    if ans is None:
        return ""
    val = ans.get("value") if isinstance(ans, dict) else ans
    opts = {
        o.get("value"): o.get("label")
        for o in (decision.get("options") or [])
        if isinstance(o, dict) and isinstance(o.get("value"), (str, int, float, bool))
    }
    vals = val if isinstance(val, list) else ([val] if val is not None else [])
    parts: list[str] = []
    for v in vals:
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)):
            parts.append(str(opts.get(v, v)))
        else:
            parts.append(json.dumps(v, sort_keys=True))
    return ", ".join(parts)


def _decision_outcome(decision: dict[str, Any]) -> str:
    """Return 'allowed'/'refused' only for approve_deny decisions; other answered
    decisions (free_text, single_select, multi_select) return 'answered'.
    """
    status = str(decision.get("status") or "")
    if status == "withdrawn":
        return "withdrawn"
    if status == "expired":
        return "expired"
    dtype = str(decision.get("type") or "")
    if dtype == "approve_deny":
        ans = decision.get("answer")
        val = ans.get("value") if isinstance(ans, dict) else ans
        if isinstance(val, str) and val.strip().lower() in _DECISION_OUTCOME_REFUSED:
            return "refused"
        return "allowed"
    return "answered"


def _decision_decided_by(decision: dict[str, Any]) -> str:
    if decision.get("status") == "withdrawn":
        return str(decision.get("withdrawn_by") or "")
    ans = decision.get("answer")
    if isinstance(ans, dict) and ans.get("answered_by"):
        return str(ans["answered_by"])
    return str(decision.get("user_id") or "")


def _request_outcome(status: str) -> str:
    s = str(status or "").lower()
    if s == "accepted":
        return "allowed"
    if s == "refused":
        return "refused"
    if s == "expired":
        return "expired"
    return "withdrawn"


def _decision_to_row(d: dict[str, Any]) -> dict[str, Any]:
    meta = d.get("metadata") if isinstance(d.get("metadata"), dict) else {}
    kind = "pairing" if meta.get("kind") == "device_pairing" else "decision"
    decided_at = float(
        d.get("answered_at") or d.get("withdrawn_at") or d.get("created_at") or 0.0
    )
    ans_text = _answer_label(d)
    return {
        "kind": kind,
        "id": str(d["id"]),
        "who_asked": str(d.get("from_name") or d.get("from_agent") or ""),
        "from_name": d.get("from_name"),
        "summary": str(d.get("question") or ""),
        "outcome": _decision_outcome(d),
        "granted": ans_text or None,
        "decided_at": decided_at,
        "decided_by": _decision_decided_by(d),
        "status": str(d.get("status") or ""),
        "project_id": d.get("project_id"),
        "from_agent": str(d.get("from_agent") or ""),
        "question": str(d.get("question") or ""),
        "answer": d.get("answer"),
        "options": d.get("options") or [],
        "notes": d.get("notes") or [],
        "metadata": meta,
        "context": str(d.get("context") or ""),
        "type": str(d.get("type") or ""),
        "priority": str(d.get("priority") or "normal"),
        "created_at": d.get("created_at"),
        "answered_at": d.get("answered_at"),
        "withdrawn_at": d.get("withdrawn_at"),
        "withdrawn_by": d.get("withdrawn_by"),
        "withdrawn_by_name": d.get("withdrawn_by_name"),
        "withdraw_reason": d.get("withdraw_reason"),
    }


async def _load_decided_decisions(
    app_state: Any, user: CurrentUser, *, resolve_names: bool
) -> list[dict[str, Any]]:
    store = getattr(app_state, "decision_store", None)
    if store is None or getattr(store, "_db", None) is None:
        return []
    clauses = ["status IN ('answered', 'withdrawn', 'expired')"]
    params: list[Any] = []
    if not user.is_admin:
        clauses.append("user_id = ?")
        params.append(user.user_id)
    sql = f"SELECT * FROM decisions WHERE {' AND '.join(clauses)}"
    async with store._db.execute(sql, params) as cur:
        rows = await cur.fetchall()
        desc = cur.description
    raw_items: list[dict[str, Any]] = []
    for r in rows:
        d = dict(zip([c[0] for c in desc], r))
        for jf in ("options", "answer", "metadata", "notes"):
            if isinstance(d.get(jf), str):
                try:
                    d[jf] = json.loads(d[jf])
                except ValueError:
                    pass
        raw_items.append(d)
    if resolve_names and raw_items:
        raw_items = await with_asker_names(app_state, raw_items)
    return [_decision_to_row(d) for d in raw_items]


async def _enrich_page_asker_names(app_state: Any, page: list[dict[str, Any]]) -> None:
    """Resolve human-readable asker names only for decision/pairing rows on the returned page."""
    dec_indices = [i for i, r in enumerate(page) if r["kind"] in ("decision", "pairing")]
    if not dec_indices:
        return
    enriched = await with_asker_names(app_state, [page[i] for i in dec_indices])
    for idx, row in zip(dec_indices, enriched):
        page[idx]["who_asked"] = str(row.get("from_name") or row.get("from_agent") or "")
        if row.get("from_name"):
            page[idx]["from_name"] = row["from_name"]
        if row.get("withdrawn_by_name"):
            page[idx]["withdrawn_by_name"] = row["withdrawn_by_name"]


async def _attach_decision_notes(app_state: Any, page: list[dict[str, Any]]) -> None:
    """Load stored decision_notes for all decision/pairing rows on the page in one query."""
    store = getattr(app_state, "decision_store", None)
    if store is None or getattr(store, "_db", None) is None:
        return
    dec_ids = [r["id"] for r in page if r["kind"] in ("decision", "pairing")]
    if not dec_ids:
        return
    ph = ",".join("?" for _ in dec_ids)
    sql = (
        "SELECT id, decision_id, author, source, text, created_at "
        f"FROM decision_notes WHERE decision_id IN ({ph}) ORDER BY created_at ASC"
    )
    try:
        async with store._db.execute(sql, dec_ids) as cur:
            rows = await cur.fetchall()
    except Exception:
        return
    by_dec: dict[str, list[dict[str, Any]]] = {}
    for nid, did, author, source, text, created_at in rows:
        by_dec.setdefault(str(did), []).append({
            "id": nid,
            "author": author,
            "source": source,
            "text": text,
            "created_at": created_at,
        })
    for r in page:
        if r["kind"] in ("decision", "pairing"):
            r["notes"] = by_dec.get(r["id"], [])


async def _load_decided_scope_requests(app_state: Any, user: CurrentUser) -> list[dict[str, Any]]:
    store = getattr(app_state, "agent_scope_requests", None)
    reg = getattr(app_state, "agent_registry", None)
    if store is None or getattr(store, "_db", None) is None:
        return []
    name_map: dict[str, str] = {}
    allowed_cids: set[str] | None = None
    if reg is not None and getattr(reg, "_db", None) is not None:
        agents = await (reg.list_all() if user.is_admin else reg.list_for_user(user.user_id))
        name_map = {
            a["canonical_id"]: str(a.get("display_name") or a.get("handle") or a["canonical_id"])
            for a in agents
        }
        if not user.is_admin:
            allowed_cids = set(name_map)
            if not allowed_cids:
                return []
    elif not user.is_admin:
        return []

    sql = "SELECT * FROM agent_scope_requests WHERE status IN ('accepted', 'refused', 'expired')"
    params: list[Any] = []
    if allowed_cids is not None:
        placeholders = ",".join("?" for _ in allowed_cids)
        sql += f" AND canonical_id IN ({placeholders})"
        params.extend(sorted(allowed_cids))
    async with store._db.execute(sql, params) as cur:
        rows = await cur.fetchall()
        desc = [c[0] for c in cur.description]

    out: list[dict[str, Any]] = []
    for raw in rows:
        r = dict(zip(desc, raw))
        req_scopes = _parse_json_list(r.get("requested_scopes"))
        granted_scopes = _parse_json_list(r.get("granted_scopes"))
        cid = str(r.get("canonical_id") or "")
        who = name_map.get(cid, cid)
        reason = str(r.get("reason") or "").strip()
        summary = reason or f"Asked for {', '.join(req_scopes) or 'access'}"
        decided_at = _iso_to_epoch(r.get("decided_ts") or r.get("created_ts"))
        out.append({
            "kind": "scope_request",
            "id": str(r["id"]),
            "who_asked": who,
            "summary": summary,
            "outcome": _request_outcome(r.get("status") or ""),
            "granted": granted_scopes if str(r.get("status")) == "accepted" else [],
            "decided_at": decided_at,
            "decided_by": str(r.get("decided_by") or ""),
            "project_id": r.get("project_id"),
            "requested_scopes": req_scopes,
        })
    return out


async def _load_decided_auth_requests(app_state: Any, user: CurrentUser) -> list[dict[str, Any]]:
    # Joining/auth requests are admin-only (same visibility as GET /api/agents/auth-requests).
    if not user.is_admin:
        return []
    store = getattr(app_state, "auth_requests", None)
    if store is None or getattr(store, "_db", None) is None:
        return []
    sql = "SELECT * FROM auth_requests WHERE status IN ('accepted', 'refused', 'expired')"
    async with store._db.execute(sql) as cur:
        rows = await cur.fetchall()
        desc = [c[0] for c in cur.description]

    out: list[dict[str, Any]] = []
    for raw in rows:
        r = dict(zip(desc, raw))
        req_scopes = _parse_json_list(r.get("requested_scopes"))
        granted_scopes = _parse_json_list(r.get("granted_scopes"))
        who = str(r.get("identity_claim") or r.get("canonical_id") or "")
        reason = str(r.get("reason") or "").strip()
        summary = reason or f"Asked to join ({', '.join(req_scopes) or 'agent access'})"
        decided_at = _iso_to_epoch(r.get("decided_ts") or r.get("created_ts"))
        out.append({
            "kind": "auth_request",
            "id": str(r["id"]),
            "who_asked": who,
            "summary": summary,
            "outcome": _request_outcome(r.get("status") or ""),
            "granted": granted_scopes if str(r.get("status")) == "accepted" else [],
            "decided_at": decided_at,
            "decided_by": str(r.get("decided_by") or ""),
            "project_id": r.get("project_id"),
            "requested_scopes": req_scopes,
        })
    return out


def _parse_json_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except ValueError:
            pass
    return []


def _matches_query(row: dict[str, Any], q_lower: str) -> bool:
    granted = row.get("granted")
    granted_parts = (
        [f"{s} {plain_scope_label(s)}" for s in granted]
        if isinstance(granted, list)
        else [str(granted or "")]
    )
    req_scopes = row.get("requested_scopes") or []
    req_parts = [f"{s} {plain_scope_label(s)}" for s in req_scopes] if isinstance(req_scopes, list) else []
    hay = " ".join(
        [
            str(row.get("who_asked") or ""),
            str(row.get("summary") or ""),
            str(row.get("outcome") or ""),
            *granted_parts,
            *req_parts,
        ]
    ).lower()
    return q_lower in hay


async def build_earlier_decisions(
    request: Request,
    user: CurrentUser,
    *,
    limit: int = 50,
    cursor: str | None = None,
    query: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Assemble one newest-first cursor-paged history list without mutating any store."""
    page_limit = max(1, min(int(limit), 200))
    cursor_key: tuple[float, str, str] | None = None
    if cursor:
        c_at, c_kind, c_id = decode_cursor(cursor)
        cursor_key = (-c_at, c_kind, c_id)

    has_query = bool(query and query.strip())
    app_state = request.app.state
    combined = [
        *(await _load_decided_decisions(app_state, user, resolve_names=has_query)),
        *(await _load_decided_scope_requests(app_state, user)),
        *(await _load_decided_auth_requests(app_state, user)),
    ]
    if status and status.strip().lower() == "decided":
        combined = [
            r for r in combined
            if r.get("outcome") not in ("withdrawn", "expired")
            and r.get("status") not in ("withdrawn", "expired")
        ]
    if has_query:
        q_lower = str(query).strip().lower()
        combined = [r for r in combined if _matches_query(r, q_lower)]

    combined.sort(key=_sort_key)
    total_count = len(combined)

    if cursor_key is not None:
        combined = [r for r in combined if _sort_key(r) > cursor_key]

    page = combined[:page_limit]
    if page:
        if not has_query:
            await _enrich_page_asker_names(app_state, page)
        await _attach_decision_notes(app_state, page)

    has_more = len(combined) > page_limit
    next_cursor = (
        encode_cursor(page[-1]["decided_at"], page[-1]["kind"], page[-1]["id"])
        if has_more and page
        else None
    )
    return {
        "items": page,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "total_count": total_count,
    }


async def handle_list_earlier_decisions(
    request: Request,
    limit: int = 50,
    cursor: str | None = None,
    q: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Route handler for GET /api/decisions/earlier.

    Only signed-in human callers and paired devices may read it; any agent token
    (registry JWT or per-agent local token) is refused with HTTP 403.
    """
    from tinyagentos.agent_token_auth import check_agent_identity
    from tinyagentos.auth_context import is_agent_token
    from tinyagentos.device_auth import current_user_or_device

    if is_agent_token(request) or getattr(request.state, "via", None) in (
        "registry_jwt_native_agent",
        "registry_jwt_deployed_agent",
    ):
        raise HTTPException(status_code=403, detail="forbidden")
    try:
        agent_cid = await check_agent_identity(request)
    except HTTPException:
        agent_cid = None
    if agent_cid is not None:
        raise HTTPException(status_code=403, detail="forbidden")

    user = await current_user_or_device(request)
    return await build_earlier_decisions(
        request, user, limit=limit, cursor=cursor, query=q, status=status
    )
