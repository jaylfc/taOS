"""App-scoped LLM gateway keys, minted at install time and revoked at uninstall.

``POST /api/llm/v1/app-keys`` mints a gateway key bound to an installing app
(kind ``app`` in :func:`tinyagentos.llm_gateway.auth.mint_for_app`). The
plaintext is returned ONCE; only its hash is stored. ``DELETE
/api/llm/v1/app-keys/{app_id}`` revokes every live key bound to that app.

Admin-only: an app key is a credential that can reach the LLM backends, so
issuing and revoking them is an operator action. The Store (or a deploy
script) calls the mint endpoint when an app is installed and the revoke
endpoint when it is removed, giving each app its own scoped key and a
per-app model allowlist. There is no LiteLLM anywhere in this path.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.auth_context import require_admin
from tinyagentos.llm_gateway.auth import mint_for_app, revoke_keys_for

router = APIRouter()


class AppKeyMintRequest(BaseModel):
    app_id: str = Field(min_length=1)
    allowed_models: list[str] = Field(default_factory=list)
    ttl_seconds: float | None = Field(default=None)


class AppKeyMintResponse(BaseModel):
    app_id: str
    key: str


@router.post("/api/llm/v1/app-keys", dependencies=[Depends(require_admin)])
async def mint_app_key(request: Request, body: AppKeyMintRequest) -> Any:
    """Mint an app-scoped gateway key; return its plaintext ONCE.

    The key is bound to ``app_id`` and may use exactly ``allowed_models`` (an
    empty list authenticates but grants no model). ``ttl_seconds`` optionally
    expires the key.
    """
    try:
        key = mint_for_app(
            body.app_id,
            body.allowed_models,
            ttl_seconds=body.ttl_seconds,
            data_dir=getattr(request.app.state, "data_dir", None),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return AppKeyMintResponse(app_id=body.app_id, key=key)


@router.delete("/api/llm/v1/app-keys/{app_id}", dependencies=[Depends(require_admin)])
async def revoke_app_keys(app_id: str, request: Request) -> Any:
    """Revoke every live gateway key bound to ``app_id``; returns how many."""
    n = revoke_keys_for(app_id, data_dir=getattr(request.app.state, "data_dir", None))
    return JSONResponse({"revoked": n, "app_id": app_id})
