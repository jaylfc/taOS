"""What the calendar route files share: who may call, and what an outcome answers."""
from __future__ import annotations

import re

from fastapi import Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import is_agent_caller
from tinyagentos.calendar_events_store import CalendarGone, CalendarNotFound, DuplicateUid
from tinyagentos.calendar_series_store import NoSuchOccurrence
from tinyagentos.calendar_store import (
    CalendarNotEmpty,
    CalendarStore,
    PreconditionFailed,
    VersionConflict,
)

_ETAG = re.compile(r'(W/)?"([^"]*)"')
VERSION_QUERY = Query(None, ge=1, description="Refuse with 409 if the stored version differs")


def people_only(request: Request) -> None:
    """403 for an agent: there is no calendar permission for agents yet."""
    if is_agent_caller(request):
        raise HTTPException(status_code=403, detail="agents have no access to the calendar")


def if_match(value: str | None = Header(None, alias="If-Match")) -> tuple[str, ...] | None:
    """The etags of an If-Match header; the write answers 412 when none is the stored one.

    None = any (no header, or ``*``). Weak tags never match (RFC 9110, 13.1.1).
    """
    if value is None or value.strip() == "*":
        return None
    return tuple(tag for weak, tag in _ETAG.findall(value) if not weak)


def get_store(request: Request) -> CalendarStore:
    store = getattr(request.app.state, "calendar_store", None)
    if store is None:
        raise HTTPException(status_code=500, detail="calendar_store not available")
    return store


def error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


async def answer(work, wrap: tuple[str, str] | None = None):
    """Run a store call and turn what it raises, or None, into the HTTP answer.

    *wrap* = (status word, key) puts the record under that key. A record with an
    etag sends it as the ETag header too.
    """
    try:
        result = await work
    except PreconditionFailed as e:
        return error(412, str(e))
    except VersionConflict as e:
        return error(409, "version conflict", current=e.current)
    except (CalendarNotEmpty, CalendarGone, DuplicateUid) as e:
        return error(409, str(e))
    except (CalendarNotFound, NoSuchOccurrence) as e:
        return error(404, str(e))
    except ValueError as e:
        return error(400, str(e))
    if result is None:
        return error(404, "not found")
    headers = {"ETag": f'"{result["etag"]}"'} if result.get("etag") else None
    body = {"status": wrap[0], wrap[1]: result} if wrap else result
    return JSONResponse(body, headers=headers)
