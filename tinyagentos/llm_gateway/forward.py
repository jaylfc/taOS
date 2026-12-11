"""One non-streaming POST or SSE stream to an OpenAI-compatible backend.

The request body is forwarded verbatim (``tools``, ``tool_choice``,
``tool_calls`` and any vendor fields included); only ``model`` is rewritten
to the backend's own id. Upstream failures become OpenAI-shaped errors, and
neither the backend's key nor its URL is ever put in a response or a log.

For streams, ``stream_options: {include_usage: true}`` is injected unless the
caller set it, and the final usage-only chunk is stripped. When the upstream
returns no usage, the call is recorded as UNKNOWN and a conservative budget
estimate is used.

One backend type does not stream SSE: hailo-ollama (pinned ref 1a3ba6be)
answers ``stream: true`` on ``/v1/chat/completions`` with Ollama NDJSON, which
is translated to OpenAI SSE chunks here (``_ndjson_to_sse``).

After every successful completion the backend's lifecycle keep-alive timer is
reset in-process (what LiteLLM's callback did over ``/api/lifecycle/notify``).

The offline model (LFM3 1.7B on-device) is handled specially:
- ``enable_thinking: false`` is sent in ``chat_template_kwargs`` on every request
- If stopped, it is started via the helper and we wait for healthy before forwarding
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
import weakref
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any, Awaitable

import httpx

from tinyagentos.llm_gateway.errors import GatewayError, model_not_found, upstream_error
from tinyagentos.llm_gateway.resolve import Route
from tinyagentos.llm_usage.pricing import Cost, cost_of, find_price, price_usage
from tinyagentos.llm_usage.usage import UNKNOWN, OpenAIStreamUsage, Usage, ensure_stream_usage, from_openai
from tinyagentos.model_activity import MODEL_ROUTE, REQUEST_FINISH, REQUEST_START

logger = logging.getLogger(__name__)

# LiteLLM's own default for an ``openai/`` entry with no api_base.
DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"
_ENV_REF = "os.environ/"
# Matches the LiteLLM router's 120s request timeout; connect fails fast.
TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)
# Upstream 4xx that describe the caller's request; passed through (redacted).
# Anything else (401/403/404: taOS's own key or config is wrong) is a 502.
_CALLER_4XX = {400, 409, 413, 422, 429}
OLLAMA_PROVIDERS = ("ollama", "ollama_chat")
# Ollama-shaped backend TYPES whose server exposes OpenAI /v1/chat/completions
# at the ref taOS installs: ollama; rkllama (install-rknpu.sh RKLLAMA_REF,
# measured: JSON and SSE); hailo-ollama (install-hailo.sh HAILO_OLLAMA_REF,
# source read: JSON, but NDJSON when streaming, see NDJSON_STREAM_BACKEND_TYPES).
OLLAMA_V1_BACKEND_TYPES = ("ollama", "rkllama", "hailo-ollama")
# Backend types whose ``stream: true`` answer is Ollama NDJSON, not SSE.
NDJSON_STREAM_BACKEND_TYPES = ("hailo-ollama",)
# LiteLLM provider prefixes that speak the OpenAI chat API with a bearer key.
OPENAI_COMPATIBLE_PROVIDERS = ("openai", "openrouter", "deepseek")
# Where a provider lives when its backend entry names no api_base.
PROVIDER_DEFAULT_BASES = {
    "openai": DEFAULT_OPENAI_BASE,
    "openrouter": "https://openrouter.ai/api/v1",
    "deepseek": "https://api.deepseek.com/v1",
}


_OFFLINE_START_LOCKS: "weakref.WeakKeyDictionary[Any, Any]" = weakref.WeakKeyDictionary()


def _offline_start_lock() -> Any:
    """One start lock per running event loop (a Lock binds to its loop)."""
    import asyncio

    loop = asyncio.get_running_loop()
    lock = _OFFLINE_START_LOCKS.get(loop)
    if lock is None:
        lock = _OFFLINE_START_LOCKS[loop] = asyncio.Lock()
    return lock


async def _ensure_offline_model_ready(state: Any) -> None:
    """Ensure the offline model is running and healthy.

    If the model is stopped, start it via the helper and wait for healthy.
    Raises GatewayError with a clear message if startup fails. Serialised so
    concurrent first requests run ``sudo start`` once: the later callers wait
    on the lock, then see the model healthy on their own status check.
    """
    async with _offline_start_lock():
        await _ensure_offline_model_ready_locked(state)


async def _ensure_offline_model_ready_locked(state: Any) -> None:
    import asyncio
    import json
    import os
    from pathlib import Path

    helper_path = Path(os.getenv("TAOS_LLM_HELPER", "/usr/local/sbin/taos-llm"))
    if not helper_path.exists():
        return  # Not available, let the normal error handling take over

    # Check status first
    try:
        proc = await asyncio.create_subprocess_exec(
            str(helper_path), "status",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
        if proc.returncode == 0:
            try:
                status = json.loads((out or b"").decode(errors="replace").strip())
                if status.get("running") and status.get("healthy"):
                    return  # Already running and healthy
            except Exception:
                pass
    except Exception:
        pass

    # Not running or not healthy - start it
    logger.info("Starting offline model...")
    try:
        proc = await asyncio.create_subprocess_exec(
            "sudo", "-n", str(helper_path), "start",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=70.0)
        if proc.returncode != 0:
            raise GatewayError(
                502,
                f"Failed to start offline model: {(out or b'').decode(errors='replace').strip()}",
                code="offline_model_start_failed",
            )
        try:
            status = json.loads((out or b"").decode(errors="replace").strip())
        except Exception:
            status = {}
        if not status.get("healthy"):
            # Wait a bit more for healthy
            for _ in range(30):  # Up to 30 seconds
                await asyncio.sleep(1)
                try:
                    proc2 = await asyncio.create_subprocess_exec(
                        str(helper_path), "status",
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                    )
                    out2, _ = await asyncio.wait_for(proc2.communicate(), timeout=5.0)
                    if proc2.returncode == 0:
                        status2 = json.loads((out2 or b"").decode(errors="replace").strip())
                        if status2.get("healthy"):
                            return
                except Exception:
                    pass
            raise GatewayError(
                502,
                "Offline model started but did not become healthy in time",
                code="offline_model_not_healthy",
            )
    except asyncio.TimeoutError:
        raise GatewayError(
            504,
            "Offline model start timed out",
            code="offline_model_start_timeout",
        ) from None
    except GatewayError:
        raise
    except Exception as exc:
        raise GatewayError(
            502,
            f"Failed to start offline model: {exc}",
            code="offline_model_start_failed",
        ) from None


def _ollama_404_error(route: Route, resp: httpx.Response) -> GatewayError:
    try:
        body = resp.json()
    except Exception:
        body = None
    err_text = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, str):
            err_text = err
        elif isinstance(err, dict):
            err_text = err.get("message", "")
    err_lower = err_text.lower()
    model = route.upstream_model or route.model_name
    if model and model.lower() in err_lower and "not found" in err_lower:
        return model_not_found(
            f"model {route.model_name!r} was not found on the backend; "
            f"pull it first (e.g. `ollama pull {model}`)"
        )
    return GatewayError(
        501,
        f"model {route.model_name!r} is served by {route.backend_name!r} backend "
        f"that does not expose the required /v1 endpoint; "
        "this backend is not yet supported by the taOS gateway",
        code="backend_not_supported",
    )


def forwardable(route: Route) -> bool:
    """True iff this module can send ``route`` a chat completion.

    OpenAI-compatible providers (``openai``, ``openrouter``, ``deepseek``:
    bearer key, ``<base>/chat/completions``) and Ollama's ``/v1`` surface.
    Whether a given Ollama-shaped BACKEND really exposes ``/v1`` is a
    property of the backend type (``OLLAMA_V1_BACKEND_TYPES``;
    ``cutover.models_problem`` checks it before moving agents).
    """
    return route.provider in OPENAI_COMPATIBLE_PROVIDERS or route.provider in OLLAMA_PROVIDERS


def _build_url(route: Route) -> str:
    default = PROVIDER_DEFAULT_BASES.get(route.provider, DEFAULT_OPENAI_BASE)
    base = (route.api_base or default).rstrip("/")
    if route.provider in OLLAMA_PROVIDERS:
        return f"{base}/v1/chat/completions"
    return f"{base}/chat/completions"


_MAX_ATTEMPTS = 10
_DEADLINE_SECONDS = 60.0
_COOLDOWN_SECONDS = 60.0
_cooldowns: dict[str, float] = {}

_budget_store_cache: Any = None
_budget_store_path_cache: str = ""


def _budget_store_for(path: str) -> Any:
    global _budget_store_cache, _budget_store_path_cache
    if _budget_store_cache is None or _budget_store_path_cache != path:
        from tinyagentos.agent_budget_store import AgentBudgetStore
        _budget_store_cache = AgentBudgetStore(path)
        _budget_store_path_cache = path
    return _budget_store_cache


def _is_in_cooldown(backend_name: str) -> bool:
    return time.monotonic() < _cooldowns.get(backend_name, 0)


def _put_in_cooldown(backend_name: str) -> None:
    _cooldowns[backend_name] = time.monotonic() + _COOLDOWN_SECONDS


def _clear_cooldowns() -> None:
    _cooldowns.clear()


def _notify_lifecycle(state: Any, backend_name: str) -> None:
    """Reset ``backend_name``'s keep-alive timer after a completion.

    The in-process twin of LiteLLM's callback, which POSTed
    ``/api/lifecycle/notify {"backend_name": ...}`` after every successful
    completion (routes/trace.py calls the same method). Best-effort: a missing
    manager or its error never fails the request.
    """
    if not backend_name:
        return
    try:
        mgr = getattr(state, "lifecycle_manager", None)
        if mgr is not None:
            mgr.notify_task_complete(backend_name)
    except Exception:  # noqa: BLE001 - never let the manager's error raise into the caller
        logger.warning("llm_gateway: lifecycle notify failed", exc_info=True)


class _SchedulerInUse:
    """The one owner of a request's scheduler in-use count.

    ``with`` it around the WHOLE attempt (key resolution, upstream call,
    stream, tracing). ``__exit__`` runs on every way out: return, a raise,
    cancellation or a client disconnect (BaseException), and
    GeneratorExit when a generator holding the ``with`` is closed early. It
    ends the use only if ``begin_use`` succeeded, so a failed begin can never
    decrement another request's count, and it is independent of the spend and
    trace recording, so an error there cannot skip it.

    The key is ``route.model_name`` and ``route.backend_name`` (the same
    spelling the request.start/finish feed uses), never the alias the caller
    typed, so two aliases of one model share one resident record.
    Best-effort: scheduler errors are logged and never fail the request.
    """

    def __init__(self, state: Any, route: Route):
        self._scheduler = getattr(state, "model_scheduler", None)
        self._model_name = getattr(route, "model_name", "")
        self._backend_name = getattr(route, "backend_name", "")
        self._backend_type = getattr(route, "backend_type", "") or ""
        self._begun = False

    def __enter__(self):
        if self._scheduler is not None and self._model_name and self._backend_name:
            try:
                self._scheduler.begin_use(
                    self._model_name, self._backend_name, self._backend_type,
                )
                self._begun = True
            except Exception:  # noqa: BLE001 - scheduler must never break a request
                logger.warning("llm_gateway: scheduler begin_use failed", exc_info=True)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._begun:
            self._begun = False
            try:
                self._scheduler.end_use(self._model_name, self._backend_name)
            except Exception:  # noqa: BLE001
                logger.warning("llm_gateway: scheduler end_use failed", exc_info=True)
        return False  # Don't suppress exceptions


def _record_spend(state: Any, principal: str, cost_usd: float) -> None:
    if cost_usd is None or cost_usd <= 0:
        return
    try:
        data_dir = getattr(state, "data_dir", None)
        if data_dir is None:
            return
        budget_path = str(Path(data_dir) / ".agent_budgets.db")
        _budget_store_for(budget_path).add_spend(principal, cost_usd)
    except Exception:  # noqa: BLE001 - never let the store's error raise into the caller
        logger.warning("llm_gateway: budget spend failed", exc_info=True)


def _conservative_budget_estimate(backend_type: str, model: str, request_text: str, response_text: str) -> float:
    prompt_tokens = max(1, len(request_text) // 4)
    completion_tokens = max(1, len(response_text) // 4)
    found = find_price(backend_type, model)
    if found:
        key, entry = found
        usage_est = Usage(input_tokens=prompt_tokens, output_tokens=completion_tokens, source=UNKNOWN)
        return price_usage(entry, usage_est)
    return max(0.0001, (prompt_tokens + completion_tokens) * 0.00001)


# ---------------------------------------------------------------------------
# Model Activity feed (#208) -- proxy hooks
#
# The gateway is where taOS actually proxies an inference request to a backend,
# so it is the natural source for request lifecycle + token-rate events.  All
# of it is best-effort telemetry: a feed failure must never fail a request.
# ---------------------------------------------------------------------------


def _activity_feed(state: Any):
    """The controller's Model Activity ring buffer, or None when unwired."""
    return getattr(state, "model_activity", None)


def _record_request_start(state: Any, route: Route, principal: str) -> float:
    """Record ``request.start`` and return a monotonic clock for the finish.

    ``principal`` is stamped as the event's ``owner``, which is what the
    /api/activity/models read surface scopes on. The gateway's caller identity
    for a session is ``user:<id>`` (``llm_gateway/auth.py``), the same spelling
    the session dependency produces on the read side.
    """
    feed = _activity_feed(state)
    if feed is not None:
        try:
            feed.record(
                REQUEST_START,
                model=route.model_name,
                owner=principal,
                backend=route.backend_name,
            )
        except Exception:  # noqa: BLE001 - telemetry never breaks a request
            logger.warning("llm_gateway: model activity request.start failed", exc_info=True)
    return time.monotonic()


def _record_request_finish(
    state: Any,
    route: Route,
    principal: str,
    started: float,
    *,
    usage: Usage | None = None,
    reason: str | None = None,
) -> None:
    """Record ``request.finish`` with duration, tokens and output token rate."""
    feed = _activity_feed(state)
    if feed is None:
        return
    duration_ms = max(0, int((time.monotonic() - started) * 1000))
    tokens_in = tokens_out = None
    if usage is not None and usage.known:
        tokens_in = usage.input_tokens
        tokens_out = usage.output_tokens
    token_rate = None
    if tokens_out is not None and duration_ms > 0:
        token_rate = round(tokens_out / (duration_ms / 1000.0), 3)
    try:
        feed.record(
            REQUEST_FINISH,
            model=route.model_name,
            owner=principal,
            backend=route.backend_name,
            duration_ms=duration_ms,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            token_rate=token_rate,
            reason=reason,
        )
    except Exception:  # noqa: BLE001 - telemetry never breaks a request
        logger.warning("llm_gateway: model activity request.finish failed", exc_info=True)


def _record_route_change(
    state: Any,
    route: Route,
    previous: Route | None,
    attempt: int,
    principal: str = "",
) -> None:
    """Record ``model.route`` when failover moves a model to another backend.

    ``principal`` is stamped as the event's ``owner`` like the request events,
    so a session that made the failing request keeps its own failover row
    instead of losing it to the admin-only controller-level bucket.
    """
    feed = _activity_feed(state)
    if feed is None or previous is None:
        return
    try:
        feed.record(
            MODEL_ROUTE,
            model=route.model_name,
            owner=principal or None,
            backend=route.backend_name,
            reason="failover",
            detail={
                "attempt": attempt,
                "previous_backend": previous.backend_name,
            },
        )
    except Exception:  # noqa: BLE001 - telemetry never breaks a request
        logger.warning("llm_gateway: model activity route change failed", exc_info=True)


async def _record_trace(
    state: Any,
    principal: str,
    model: str,
    usage: Usage,
    cost: Cost,
    backend_type: str,
    request_text: str,
    response_text: str,
    duration_ms: int,
    status: str,
    estimated: bool = False,
) -> None:
    registry = getattr(state, "trace_registry", None)
    if registry is None:
        return
    try:
        store = await registry.get(principal)
        payload: dict[str, Any] = {
            "status": status,
            "messages": [],
            "response": response_text,
            "metadata": {"model": model, "backend_name": backend_type},
        }
        if estimated:
            payload["usage_estimated"] = True
        await store.record(
            kind="llm_call",
            agent_name=principal,
            model=model,
            backend_name=backend_type,
            duration_ms=duration_ms,
            tokens_in=usage.input_tokens,
            tokens_out=usage.output_tokens,
            cost_usd=cost.usd if cost and cost.usd is not None else None,
            payload=payload,
        )
    except Exception:  # noqa: BLE001 - never let the store's error raise into the caller
        logger.warning("llm_gateway: trace record failed", exc_info=True)


def _mirror_reasoning(target) -> bool:  # noqa: ANN001
    """Add ``reasoning_content`` (same text) beside upstream ``reasoning``.

    LiteLLM answered with ``reasoning_content``; OpenRouter-style upstreams
    send ``reasoning`` (+ ``reasoning_details``). Clients that read either
    (hermes, openclaw) are unaffected by the copy; a client that reads only
    ``reasoning_content`` keeps working after LiteLLM is gone. Upstream's own
    fields are left as they are and an upstream ``reasoning_content`` is never
    overwritten. Returns True when ``target`` was changed.
    """
    if not isinstance(target, dict) or "reasoning_content" in target:
        return False
    reasoning = target.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning:
        return False
    target["reasoning_content"] = reasoning
    return True


def _mirror_choices(body, field: str) -> bool:  # noqa: ANN001
    """``_mirror_reasoning`` on ``choices[*][field]``; True if any changed."""
    changed = False
    if isinstance(body, dict):
        for choice in body.get("choices") or []:
            if isinstance(choice, dict) and _mirror_reasoning(choice.get(field)):
                changed = True
    return changed


def _status_error(resp: httpx.Response, route: Route, api_key: str | None) -> GatewayError | None:
    """The error for a non-2xx upstream answer, or None for a 2xx.

    Shared by the streaming and non-streaming paths so both fail over (5xx,
    401/403/404: a 502) and redact the same way. The upstream body is never
    relayed as-is: only a caller-4xx message survives, with the key redacted.
    """
    status = resp.status_code
    if status in _CALLER_4XX:
        return _caller_error(resp, route, api_key)
    if status == 404 and route.provider in OLLAMA_PROVIDERS:
        return _ollama_404_error(route, resp)
    if not 200 <= status < 300:
        return upstream_error(f"the backend for model {route.model_name!r} failed (HTTP {status})")
    return None

async def _apply_model_settings(
    body: dict,
    principal: str,
    route: Route,
    state: Any,
    chat_id: str | None = None,
) -> tuple[dict, str | None]:
    """Resolve and apply model settings for a request.

    Returns (modified_body, dropped_header_value).
    """
    from tinyagentos.model_settings import resolve_settings, apply_settings

    model_settings_store = getattr(state, "model_settings_store", None)
    if model_settings_store is None or getattr(model_settings_store, "_db", None) is None:
        return body, None

    try:
        resolved = await resolve_settings(
            store=model_settings_store,
            caller_id=principal,
            model_name=route.model_name,
            chat_id=chat_id,
            request_body=body,
            route=route,
        )
        return apply_settings(body, resolved, route)
    except ValueError as e:
        from tinyagentos.llm_gateway.errors import bad_request
        raise bad_request(str(e))


async def _get_chat_id_for_request(state: Any, principal: str, request: Any | None) -> str | None:
    """Get the chat_id for a request from header or turn registry.

    Priority:
    1. x-taos-chat-id header (if caller is member of that channel)
    2. Turn registry (if exactly one active turn for this agent)
    """
    from tinyagentos.model_settings.turn_registry import get_turn_registry
    if request is not None:
        headers = getattr(request, "headers", None)
        if headers:
            chat_id = headers.get("x-taos-chat-id")
            if chat_id:
                channel_store = getattr(state, "chat_channels", None)
                if channel_store:
                    try:
                        channel = await channel_store.get_channel(chat_id)
                    except Exception:
                        channel = None
                    members = (channel or {}).get("members") or []
                    if channel and principal in members:
                        return chat_id
                # Not a member or missing channel: ignore header silently.

    if isinstance(principal, str) and principal.startswith("agent:"):
        turn_registry = get_turn_registry()
        channel = await turn_registry.get_channel_for_agent(principal)
        if channel and channel != "ambiguous":
            return channel

    return None


async def _chat_completion_one(
    route: Route,
    body: dict,
    principal: str,
    state: Any,
    request: Any | None = None,
) -> tuple[dict, str | None]:
    """Single non-streaming attempt against one backend, with ITS OWN key.

    Returns (response_data, dropped_settings_header).
    """
    chat_id = await _get_chat_id_for_request(state, principal, request)
    body, dropped_header = await _apply_model_settings(body, principal, route, state, chat_id)

    # Handle offline model: ensure it's running and add enable_thinking=false
    metadata = getattr(route, "metadata", {}) or {}
    if metadata.get("offline"):
        await _ensure_offline_model_ready(state)

    api_key = await resolve_api_key(state, route.api_key_ref)
    url = _build_url(route)
    payload = dict(body)
    payload["model"] = route.upstream_model
    if metadata.get("offline"):
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    headers = {"content-type": "application/json"}
    if api_key:
        headers["authorization"] = f"Bearer {api_key}"
    what = f"the backend for model {route.model_name!r}"

    with _SchedulerInUse(state, route):
        started = _record_request_start(state, route, principal)
        finished = False

        def _finish(**kw) -> None:
            """request.finish exactly once, on every exit path."""
            nonlocal finished
            if finished:
                return
            finished = True
            _record_request_finish(state, route, principal, started, **kw)

        try:
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
                    resp = await client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException:
                _finish(reason="timeout")
                raise upstream_error(f"{what} timed out") from None
            except httpx.HTTPError:
                _finish(reason="unreachable")
                raise upstream_error(f"{what} could not be reached") from None

            err = _status_error(resp, route, api_key)
            if err is not None:
                _finish(reason=f"http_{resp.status_code}")
                raise err
            try:
                data = resp.json()
            except ValueError:
                data = None
            if not isinstance(data, dict):
                _finish(reason="bad_response")
                raise upstream_error(f"{what} returned a response that is not a JSON object")
            _mirror_choices(data, "message")

            request_text = json.dumps(body)
            response_text = json.dumps(data)
            usage = from_openai(data)
            if not usage.known:
                cost = Cost(None, False, "usage not reported by the backend")
                await _record_trace(state, principal, route.upstream_model, usage, cost, route.backend_name, request_text, response_text, 0, "success", estimated=True)
                estimate = _conservative_budget_estimate(route.backend_name, route.upstream_model, request_text, response_text)
                if estimate > 0:
                    _record_spend(state, principal, estimate)
            else:
                cost = cost_of(route.backend_type or route.backend_name, route.upstream_model, usage)
                await _record_trace(state, principal, route.upstream_model, usage, cost, route.backend_name, request_text, response_text, 0, "success", estimated=False)
                if cost and cost.usd and cost.usd > 0:
                    _record_spend(state, principal, cost.usd)
            _finish(usage=usage)
            _notify_lifecycle(state, route.backend_name)
        finally:
            # Cancellation, a client disconnect or an error in tracing must
            # not leave a request.start without its request.finish.
            _finish(reason="aborted")
    return data, dropped_header


def _event_stream_for_route(
    route: Route,
    body: dict,
    principal: str,
    state: Any,
) -> AsyncGenerator[bytes, None]:
    """Single streaming attempt against one backend, with ITS OWN key."""
    url = _build_url(route)
    payload = dict(body)
    payload["model"] = route.upstream_model
    offline = bool((getattr(route, "metadata", {}) or {}).get("offline"))

    ndjson = route.backend_type in NDJSON_STREAM_BACKEND_TYPES

    caller_asked_for_usage = False
    stream_opts = body.get("stream_options")
    if isinstance(stream_opts, dict):
        caller_asked_for_usage = bool(stream_opts.get("include_usage"))

    # An NDJSON backend sends no usage chunk to ask for (and its parser's
    # tolerance of the field is unmeasured): its body goes as the caller sent it.
    if not caller_asked_for_usage and not ndjson:
        payload = dict(ensure_stream_usage(body))
        payload["model"] = route.upstream_model
    if offline:
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    request_text = json.dumps(body)

    async def _gen():
        started = _record_request_start(state, route, principal)
        finished = False

        def _finish(*, usage=None, reason=None) -> None:
            """Record request.finish exactly once, on every exit path."""
            nonlocal finished
            if finished:
                return
            finished = True
            _record_request_finish(state, route, principal, started, usage=usage, reason=reason)

        async def _pump():
            if offline:
                try:
                    await _ensure_offline_model_ready(state)
                except GatewayError:
                    _finish(reason="offline_model_not_ready")
                    raise
            api_key = await resolve_api_key(state, route.api_key_ref)
            headers = {"content-type": "application/json"}
            if api_key:
                headers["authorization"] = f"Bearer {api_key}"
            usage_tracker = OpenAIStreamUsage()
            completion_text: list[str] = []
            _buf = b""
            async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
                try:
                    req = client.build_request("POST", url, json=payload, headers=headers)
                    upstream_resp = await client.send(req, stream=True)
                except httpx.TimeoutException:
                    _finish(reason="timeout")
                    raise upstream_error("the backend timed out") from None
                except httpx.HTTPError:
                    _finish(reason="unreachable")
                    raise upstream_error("the backend could not be reached") from None
                if not 200 <= upstream_resp.status_code < 300:
                    # Map it exactly like the non-streaming path, BEFORE any byte
                    # is yielded, so a 5xx fails over and nothing unredacted leaks.
                    try:
                        err_body = await upstream_resp.aread()
                    except Exception:  # noqa: BLE001 - the status alone decides
                        err_body = b""
                    finally:
                        await upstream_resp.aclose()
                    _finish(reason=f"http_{upstream_resp.status_code}")
                    err = _status_error(
                        httpx.Response(upstream_resp.status_code, content=err_body), route, api_key,
                    )
                    raise err if err is not None else upstream_error("the backend failed")
                try:
                    if ndjson:
                        async for out in _ndjson_to_sse(upstream_resp, body.get("model") or route.model_name,
                                                        completion_text):
                            yield out
                    else:
                        async for raw in upstream_resp.aiter_raw():
                            if not raw:
                                continue
                            _buf += raw
                            while True:
                                idx = _buf.find(b"\n\n")
                                if idx < 0:
                                    _check_frame_size(len(_buf))
                                    break
                                _check_frame_size(idx)
                                msg = _buf[:idx]
                                _buf = _buf[idx + 2:]
                                msg_str = msg.decode("utf-8", errors="replace").strip()
                                if not msg_str:
                                    continue
                                data = msg_str[5:].strip() if msg_str.startswith("data: ") else msg_str
                                if data == "[DONE]":
                                    yield (msg_str + "\n\n").encode("utf-8")
                                    continue
                                try:
                                    chunk = json.loads(data)
                                except ValueError:
                                    yield (msg_str + "\n\n").encode("utf-8")
                                    continue
                                is_usage_only = isinstance(chunk, dict) and isinstance(chunk.get("usage"), dict) and not chunk.get("choices")
                                if (not is_usage_only and msg_str.startswith("data: ")
                                        and _mirror_choices(chunk, "delta")):
                                    # Re-serialised ONLY when a delta gained reasoning_content.
                                    msg_str = "data: " + json.dumps(chunk)
                                if caller_asked_for_usage or not is_usage_only:
                                    yield (msg_str + "\n\n").encode("utf-8")
                                if is_usage_only or caller_asked_for_usage:
                                    usage_tracker.feed(chunk)
                                if not is_usage_only:
                                    for choice in chunk.get("choices", []):
                                        delta = choice.get("delta", {})
                                        content = delta.get("content")
                                        if isinstance(content, str):
                                            completion_text.append(content)
                finally:
                    await upstream_resp.aclose()

            usage = usage_tracker.result()
            response_text = "".join(completion_text)
            if not usage.known:
                cost = Cost(None, False, "usage not reported by the backend")
                await _record_trace(state, principal, route.upstream_model, usage, cost, route.backend_name, request_text, response_text, 0, "success", estimated=True)
                estimate = _conservative_budget_estimate(route.backend_name, route.upstream_model, request_text, response_text)
                if estimate > 0:
                    _record_spend(state, principal, estimate)
            else:
                cost = cost_of(route.backend_type or route.backend_name, route.upstream_model, usage)
                await _record_trace(state, principal, route.upstream_model, usage, cost, route.backend_name, request_text, response_text, 0, "success", estimated=False)
                if cost and cost.usd and cost.usd > 0:
                    _record_spend(state, principal, cost.usd)
            _finish(usage=usage)
            _notify_lifecycle(state, route.backend_name)

        # The in-use count is held by this ``with`` and nothing else: it is
        # released on every exit of the generator (return, raise, cancel,
        # GeneratorExit) and only if it was taken. It lives inside the
        # generator, so a generator closed before its first step never took it.
        with _SchedulerInUse(state, route):
            try:
                async for chunk in _pump():
                    yield chunk
            finally:
                # Covers GeneratorExit (client disconnect), cancellation, a raise
                # from resolve_api_key, or a mid-stream upstream error: the feed
                # never keeps a request.start without a matching request.finish.
                _finish(reason="aborted")

    return _gen()



async def _event_stream_for_route_with_settings(
    route: Route,
    body: dict,
    principal: str,
    state: Any,
    request: Any | None = None,
) -> AsyncGenerator[bytes, None]:
    """Apply model settings, then stream from one backend."""
    chat_id = await _get_chat_id_for_request(state, principal, request)
    body, _dropped_header = await _apply_model_settings(body, principal, route, state, chat_id)
    async for chunk in _event_stream_for_route(route, body, principal, state):
        yield chunk

_NDJSON_FINISH = {"stop": "stop", "length": "length"}


# Largest single SSE event or NDJSON line a backend stream may send. A read
# timeout bounds silence, not size: without this a backend that streams bytes
# and never a delimiter grows the buffer until the controller runs out of RAM.
_MAX_STREAM_FRAME_BYTES = 4 * 1024 * 1024


def _check_frame_size(n: int) -> None:
    if n > _MAX_STREAM_FRAME_BYTES:
        raise upstream_error("the backend sent an oversized stream frame")


async def _ndjson_to_sse(
    upstream_resp: httpx.Response,
    model: str,
    completion_text: list[str],
) -> AsyncGenerator[bytes, None]:
    """hailo-ollama's streamed NDJSON -> OpenAI ``chat.completion.chunk`` SSE.

    Each upstream line is ``{"message": {"role", "content"}, "done": false}``;
    the last is ``{"done": true, "done_reason": "stop"|"length", ...}``. Lines
    may arrive split across reads, so bytes are buffered to each newline. The
    first chunk's delta carries ``role: assistant``; the last carries the
    mapped ``finish_reason``; ``data: [DONE]`` ends the stream. An error line, or EOF before
    ``done: true``, raises instead (see the error-line comment below). ``model`` is the name the caller
    asked for, as the Anthropic translator reports it.

    No usage chunk is emitted even when the caller asked for
    ``include_usage``: hailo reports no prompt token count, and the SSE path
    likewise emits none when its upstream sends none. The call is recorded
    through the existing estimated-usage path. Tokens are appended to
    ``completion_text`` for that estimate.
    """
    chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())
    role_sent = False
    finish: str | None = None

    def frame(delta: dict, finish_reason: str | None) -> bytes:
        chunk = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
        }
        return f"data: {json.dumps(chunk)}\n\n".encode("utf-8")

    buf = b""
    async for raw in upstream_resp.aiter_raw():
        if not raw:
            continue
        buf += raw
        while finish is None:
            idx = buf.find(b"\n")
            if idx < 0:
                _check_frame_size(len(buf))
                break
            _check_frame_size(idx)
            line, buf = buf[:idx].strip(), buf[idx + 1:]
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                logger.debug("llm_gateway: skipped a non-JSON NDJSON line")
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("error") is not None:
                # Before the first byte this fails over like a 5xx; after it,
                # _stream_with_retry re-raises and the stream aborts with no
                # finish chunk and no [DONE], as the SSE path does. Ending it
                # with "stop" would pass a cut-off answer off as complete.
                raise upstream_error("the backend failed mid-stream")
            message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
            content = message.get("content")
            if isinstance(content, str) and content:
                delta: dict = {"content": content}
                if not role_sent:
                    delta = {"role": "assistant", **delta}
                    role_sent = True
                completion_text.append(content)
                yield frame(delta, None)
            if obj.get("done") is True:
                finish = _NDJSON_FINISH.get(str(obj.get("done_reason") or ""), "stop")
        if finish is not None:
            break
    if finish is None:
        # EOF without done=true is a truncated answer, not a finished one.
        raise upstream_error("the backend closed the stream before it finished")
    yield frame({} if role_sent else {"role": "assistant"}, finish)
    yield b"data: [DONE]\n\n"


async def _call_with_retry(
    routes: list[Route],
    call_one: Callable[[Route], Awaitable[Any]],
    state: Any = None,
    principal: str = "",
) -> Any:
    deadline = time.monotonic() + _DEADLINE_SECONDS
    last_exc: GatewayError | None = None

    healthy = [r for r in routes if not _is_in_cooldown(r.backend_name)]
    cooled = [r for r in routes if _is_in_cooldown(r.backend_name)]
    ordered = healthy + cooled

    for attempt, route in enumerate(ordered):
        if attempt >= _MAX_ATTEMPTS:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if attempt > 0:
            _record_route_change(state, route, ordered[attempt - 1], attempt, principal)
        try:
            return await call_one(route)
        except GatewayError as exc:
            if exc.status >= 500:
                logger.warning("llm_gateway: backend %r failed (%s) for model %r, trying next",
                               route.backend_name, exc.message, route.model_name)
                _put_in_cooldown(route.backend_name)
                last_exc = exc
            else:
                raise

    if last_exc is not None:
        raise last_exc
    raise upstream_error("all backends failed for model")


async def _stream_with_retry(
    routes: list[Route],
    stream_one: Callable[[Route], AsyncGenerator[bytes, None]],
    state: Any = None,
    principal: str = "",
) -> AsyncGenerator[bytes, None]:
    deadline = time.monotonic() + _DEADLINE_SECONDS
    last_exc: GatewayError | None = None

    healthy = [r for r in routes if not _is_in_cooldown(r.backend_name)]
    cooled = [r for r in routes if _is_in_cooldown(r.backend_name)]
    ordered = healthy + cooled

    for attempt, route in enumerate(ordered):
        if attempt >= _MAX_ATTEMPTS:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break

        if attempt > 0:
            _record_route_change(state, route, ordered[attempt - 1], attempt, principal)

        first_byte_sent = False
        try:
            gen = stream_one(route)
            try:
                async for chunk in gen:
                    first_byte_sent = True
                    yield chunk
                return
            finally:
                # Close the attempt NOW when our own consumer closes us, so its
                # cleanup (spend accounting) never waits on gc finalisation.
                await gen.aclose()
        except (GatewayError, httpx.HTTPError) as exc:
            if first_byte_sent:
                raise
            if isinstance(exc, GatewayError) and exc.status < 500:
                raise
            logger.warning("llm_gateway: backend %r stream failed (%s) for model %r, trying next",
                           route.backend_name, type(exc).__name__, route.model_name)
            _put_in_cooldown(route.backend_name)
            last_exc = exc if isinstance(exc, GatewayError) else upstream_error(str(exc))

    if last_exc is not None:
        raise last_exc
    raise upstream_error("all backends failed for model")


async def resolve_api_key(state, ref: str | None) -> str | None:
    """A literal key, or ``os.environ/<name>`` looked up in the secrets store
    (where the LiteLLM path gets it) and then the process environment."""
    if not ref:
        return None
    if not ref.startswith(_ENV_REF):
        return ref
    name = ref[len(_ENV_REF):]
    store = getattr(state, "secrets", None)
    if store is not None:
        try:
            rec = await store.get(name)
        except Exception:  # noqa: BLE001 - never let the store's error text out
            logger.warning("llm_gateway: secret lookup failed for a backend key")
            rec = None
        if rec and rec.get("value"):
            return rec["value"]
    return os.environ.get(name) or None


def _redact(text: str, *secrets: str | None) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "[redacted]")
    return text


def _caller_error(resp: httpx.Response, route: Route, api_key: str | None) -> GatewayError:
    status = resp.status_code
    message, type_, code = f"the backend rejected the request (HTTP {status})", "invalid_request_error", None
    try:
        err = resp.json().get("error")
    except Exception:  # noqa: BLE001 - not JSON, or not an object
        err = None
    if isinstance(err, dict):
        if isinstance(err.get("message"), str) and err["message"]:
            message = err["message"]
        if isinstance(err.get("type"), str) and err["type"]:
            type_ = err["type"]
        if isinstance(err.get("code"), str):
            code = err["code"]
    elif isinstance(err, str) and err:
        message = err
    return GatewayError(status, _redact(message, api_key, route.api_base), type=type_, code=code)


async def chat_completion(routes: list[Route], body: dict, principal: str, state: Any, request: Any | None = None) -> tuple[dict, str | None]:
    """One non-streaming POST with retry/failover across backends.

    Tries each candidate in order on connect error, timeout, or upstream 5xx.
    4xx errors are returned as-is. A backend that fails goes into a short
    cooldown so the next request does not pay the timeout again. Each
    attempt resolves and sends only that backend's own key.

    Returns (response_data, dropped_settings_header).
    """
    return await _call_with_retry(
        routes,
        lambda route: _chat_completion_one(route, body, principal, state, request),
        state,
        principal,
    )


async def _close_gen(gen: AsyncGenerator) -> None:
    """Background task: close an async generator (``aclose`` is not itself a
    coroutine function, so Starlette would run it in a thread, unawaited)."""
    await gen.aclose()


async def chat_completion_stream(
    routes: list[Route],
    body: dict,
    principal: str,
    state: Any,
    request: Any | None = None,
) -> Any:
    """One SSE stream with retry/failover across backends.

    Retries only before any byte has been sent to the caller. Once the first
    chunk is yielded the stream is not retried, to avoid duplicating output.
    """
    from fastapi.responses import StreamingResponse
    from starlette.background import BackgroundTask

    gen = _stream_with_retry(
        routes,
        lambda route: _event_stream_for_route_with_settings(route, body, principal, state, request),
        state,
        principal,
    )
    try:
        first = await gen.__anext__()
    except StopAsyncIteration:
        return StreamingResponse((), media_type="text/event-stream", headers={"cache-control": "no-cache"})
    except GatewayError as exc:
        return exc.response()

    async def _full():
        try:
            yield first
            async for chunk in gen:
                yield chunk
        finally:
            # A client that goes away closes THIS generator: close the retry
            # loop with it, so the attempt's in-use count and spend settle now
            # and not whenever gc finalises ``gen``.
            await gen.aclose()

    # ``background`` also closes ``gen`` when the response is dropped before
    # ``_full`` ever starts (a started generator is closed by its finally).
    return StreamingResponse(
        _full(), media_type="text/event-stream", headers={"cache-control": "no-cache"},
        background=BackgroundTask(_close_gen, gen),
    )
