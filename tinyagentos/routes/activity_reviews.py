"""Report a code review asked for by an agent, for the Activity picture.

The token proves which agent asks. The agent of the token IS the one that asks:
the body carries no field for another agent. Each step is recorded as a pulse so
the Reviewer place on the Activity screen can show the review and its model.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator

from tinyagentos.activity.feed import ANSWER, REQUEST, REVIEWER
from tinyagentos.activity.models import PREFIX
from tinyagentos.activity.model_switches import note
from tinyagentos.agent_token_auth import check_agent_identity
from tinyagentos.rate_limit import MovingWindowLimiter

router = APIRouter()

STEPS = ("asked", "model_asked", "model_answered", "done")
MODEL_STEPS = {"model_asked", "model_answered"}
RESULTS = {"pass", "block", "none"}
_MODEL_RE = re.compile(r"[A-Za-z0-9._:/-]+")
_WINDOW_SECS = 600
_MAX_PER_WINDOW = 60
_limiter = MovingWindowLimiter(_MAX_PER_WINDOW, _WINDOW_SECS)


def _limited(request: Request, key: str) -> JSONResponse | None:
    if _limiter.check(key):
        return None
    retry = _limiter.retry_after(key)
    return JSONResponse(
        {"error": "rate_limited", "retry_after": retry},
        status_code=429,
        headers={"Retry-After": str(max(1, int(retry)))},
    )


class ReviewStepIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    step: str
    model: str | None = None
    result: str | None = None
    review: str | None = None

    @field_validator("step")
    @classmethod
    def _step(cls, v: str) -> str:
        if v not in STEPS:
            raise ValueError(f"must be one of {', '.join(STEPS)}")
        return v

    @field_validator("model")
    @classmethod
    def _model(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not v or len(v) > 120 or not _MODEL_RE.fullmatch(v):
            raise ValueError("at most 120 characters: letters, digits and ._:/-")
        return v

    @field_validator("result")
    @classmethod
    def _result(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in RESULTS:
            raise ValueError(f"must be one of {', '.join(sorted(RESULTS))}")
        return v

    @field_validator("review")
    @classmethod
    def _review(cls, v: str | None) -> str | None:
        if v is not None and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", v):
            raise ValueError("must be 1-64 characters: letters, digits and ._-")
        return v


@router.post("/api/activity/reviews", status_code=204)
async def report_review(body: ReviewStepIn, request: Request):
    canonical_id = await check_agent_identity(request)
    if canonical_id is None:
        raise HTTPException(status_code=401, detail="agent identity required")
    if (limited := _limited(request, canonical_id)) is not None:
        return limited

    if body.step in MODEL_STEPS:
        if not body.model:
            raise HTTPException(status_code=422, detail="model is required for this step")
        if body.result is not None:
            raise HTTPException(status_code=422, detail="result is not accepted for this step")
    else:
        if body.model is not None:
            raise HTTPException(status_code=422, detail="model is not accepted for this step")
        if body.step == "done":
            if body.result is None:
                raise HTTPException(status_code=422, detail="result is required for done")
        elif body.result is not None:
            raise HTTPException(status_code=422, detail="result is not accepted for this step")

    feed = request.app.state.activity_feed
    if body.step == "asked":
        feed.record(REQUEST, canonical_id, REVIEWER, about=body.review or "")
    elif body.step == "model_asked":
        service = PREFIX + (body.model[len(PREFIX):] if body.model and body.model.startswith(PREFIX) else body.model)
        feed.record(REQUEST, canonical_id, service, by=REVIEWER, about=body.review or "")
        note(request.app.state, body.step, canonical_id, service)
    elif body.step == "model_answered":
        service = PREFIX + (body.model[len(PREFIX):] if body.model and body.model.startswith(PREFIX) else body.model)
        feed.record(ANSWER, canonical_id, service, by=REVIEWER, about=body.review or "")
        note(request.app.state, body.step, canonical_id, service)
    else:
        feed.record(ANSWER, canonical_id, REVIEWER, detail=body.result or "", about=body.review or "")
    return None
