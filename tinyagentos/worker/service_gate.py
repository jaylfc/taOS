"""Worker-side service gate for taos-worker:// forwarded requests."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx

from tinyagentos.worker.link_pin import load_pin
from tinyagentos.worker.service_drain import DrainingRoutes
from tinyagentos.worker.service_kinds import KIND_RULES
from tinyagentos.worker.service_manifest import ServiceManifest, load_manifests

logger = logging.getLogger(__name__)

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade",
    "host", "content-length",
}
RESERVED_PREFIX = "_worker"
RECONNECT_GRACE_S_DEFAULT = 25
# The controller names the job of a picture with this header (asset_gen.comfyui_client.HOLDER_HEADER).
HOLDER_HEADER = "x-taos-holder"
_HOLDER_PATHS = {"/engine/load", "/engine/unload", "/engine/renew"}
_JSON = {"content-type": "application/json"}
_NO_SIG = object()


def _err(status: int, message: str) -> "GateResponse":
    return GateResponse(status, dict(_JSON), json.dumps({"error": message}).encode("utf-8"))


def _bad_path(raw: str) -> bool:
    for s in (raw, unquote(raw)):
        low = s.lower()
        if ".." in low or "%2e" in low or "%2f" in low or "\\" in low or "%5c" in low:
            return True
    return False


def _normalize_path(path: str) -> str:
    if not path.startswith("/"):
        path = "/" + path
    return path


def _pair_ok(rules, method: str, path: str) -> bool:
    method = method.upper()
    for rule_method, pattern in rules:
        if rule_method != "*" and rule_method.upper() != method:
            continue
        if pattern.endswith("*"):
            if path.startswith(pattern[:-1]):
                return True
        elif path == pattern:
            return True
    return False

def _releases(kind: str, path: str) -> bool:
    action = (KIND_RULES.get(kind) or ((), (), ""))[2]
    return bool(action and path == action)

def _drop_resp(name: str) -> bool:
    low = name.lower()
    # httpx already unpacked the body; passing content-encoding on breaks the reader.
    return low in HOP_BY_HOP or low.startswith("proxy-") or low == "content-encoding"


def _read_holder(body: bytes):
    try:
        payload = json.loads((body.decode("utf-8") if body else "") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _err(409, "holder required")
    if not isinstance(payload, dict):
        return _err(400, "body must be a JSON object")
    if "holder" not in payload or payload["holder"] is None or payload["holder"] == "":
        return _err(409, "holder required")
    holder = payload["holder"]
    if not isinstance(holder, str):
        return _err(400, "body must be a JSON object")
    if len(holder) > 200:
        return _err(400, "holder too long")
    return payload, holder


def _json_op(body: bytes):
    try:
        data = json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, False
    if not isinstance(data, dict) or "op" not in data:
        return None, False
    return data.get("op"), True


@dataclass
class GateRequest:
    stream: int
    method: str
    service: str
    path: str
    query: str = ""
    headers: list = field(default_factory=list)
    body: bytes = b""
    timeout_s: float | None = None


@dataclass
class GateResponse:
    status: int
    headers: dict | list = field(default_factory=dict)
    body: bytes = b""


class ServiceGate:
    def __init__(self, manifests: list[ServiceManifest], *, worker_name: str, controller_fingerprint: str = "",
                 transport: httpx.AsyncBaseTransport | None = None, reconnect_grace_s: int = RECONNECT_GRACE_S_DEFAULT,
                 state_dir: Path | None = None, services_dir: Path | None = None, clock=None, sleep=None):
        self._worker_name = worker_name
        self._fingerprint = controller_fingerprint or ""
        self._transport = transport
        self._reconnect_grace_s = reconnect_grace_s
        self._state_dir = Path(state_dir) if state_dir is not None else None
        self._services_dir = Path(services_dir) if services_dir is not None else None
        self._clock = clock or time.monotonic
        self._sleep = sleep or asyncio.sleep
        self._manifests = {m.id: m for m in manifests}
        self._draining = DrainingRoutes(self._clock)
        self._sig: Any = _NO_SIG
        self._heartbeat_rows: list[dict] = []
        self._last_holder: dict[str, str] = {}
        self._down_at: float | None = None
        self._deadman_task: asyncio.Task | None = None
        self._done: set[str] = set()
        self._tries: dict[str, int] = {}
        self._next_try: dict[str, float] = {}
        self._stopped = False
        if self._services_dir is not None:
            try:
                self._reload_if_changed()
            except Exception:
                logger.warning("worker service manifests not loaded")

    def _prefix(self) -> str | None:
        """Read the pin on each call. It can be written after the worker starts."""
        if self._state_dir is not None:
            try:
                raw = load_pin(self._state_dir)
            except (OSError, ValueError):
                return None
        else:
            raw = self._fingerprint
        if not raw:
            return None
        prefix = raw[:16]
        if not prefix or prefix == "unknown":
            return None
        return prefix

    def _allowed(self, manifest: ServiceManifest, method: str, path: str) -> bool:
        spec = KIND_RULES.get(manifest.kind)
        if spec is None:
            return False
        rules = spec[1] if path.startswith("/engine/") else spec[0]
        if not _pair_ok(rules, method, path):
            return False
        if manifest.allowlist is None:
            return True
        return _pair_ok([(item["method"], item["path"]) for item in manifest.allowlist], method, path)

    def _request_headers(self, headers, token: str | None) -> dict[str, str]:
        out: dict[str, str] = {}
        for item in headers or []:
            key, value = item[0], item[1]
            low = key.lower()
            if low in HOP_BY_HOP or low.startswith("proxy-") or low in ("authorization", HOLDER_HEADER):
                continue
            out[key] = value
        if token:
            out["Authorization"] = f"Bearer {token}"
        out["Accept-Encoding"] = "identity"
        return out

    def _ctl_token(self, manifest: ServiceManifest) -> str | None:
        if manifest.ctl is None:
            return None
        text = Path(manifest.ctl.token_file).read_text(encoding="utf-8").strip()
        return text or None

    def _dir_sig(self):
        directory = self._services_dir
        if directory is None:
            return None
        if not directory.exists():
            return None
        if not directory.is_dir():
            raise OSError("services directory")
        rows = []
        for path in sorted(directory.iterdir()):
            if path.suffix != ".json" or not path.is_file():
                continue
            st = path.stat()
            rows.append((path.name, st.st_mtime_ns, st.st_size, st.st_mode))
        return tuple(rows)

    def _reload_if_changed(self) -> None:
        if self._services_dir is None:
            return
        if self._down_at is None:  # while the link is down the dead-man still needs these routes
            self._draining.prune()
        sig = self._dir_sig()
        if sig == self._sig:
            return
        loaded = [] if sig is None else load_manifests(self._services_dir, reconnect_grace_s=self._reconnect_grace_s)
        new = {m.id: m for m in loaded}
        self._draining.replace(self._manifests, new, self._last_holder, link_down=self._down_at is not None)
        self._manifests = new
        self._sig = sig

    def _all_routes(self) -> dict[str, ServiceManifest]:
        return {**self._draining.routes, **self._manifests}

    def _may_finish(self, sid: str, method: str, path: str, holder: str | None) -> bool:
        held = self._last_holder.get(sid)
        same = bool(held and holder) and held in (holder, f"{self._prefix()}:{holder}")
        return self._draining.allows(method, path, same_holder=same)

    def heartbeat_services(self) -> list[dict]:
        """Public service list for the heartbeat. A bad directory never raises."""
        try:
            self._reload_if_changed()
            rows = [m.heartbeat_record() for m in self._manifests.values()]
        except Exception:
            logger.warning("worker service list unavailable")
            return list(self._heartbeat_rows)
        self._heartbeat_rows = rows
        return list(rows)

    def stop(self) -> None:
        self._stopped = True
        self._down_at = None
        task = self._deadman_task
        self._deadman_task = None
        if task is not None and not task.done():
            task.cancel()

    async def on_link_down(self) -> None:
        if self._stopped or self._down_at is not None:
            return
        self._down_at = self._clock()
        self._deadman_task = asyncio.create_task(self._deadman_loop())

    async def on_link_up(self) -> None:
        self._down_at = None
        self._done.clear()
        self._tries.clear()
        self._next_try.clear()
        await self._cancel_task()

    async def on_link_down_for(self, seconds: float) -> None:
        """Test hook: cancel the owned task and sweep once at this elapsed time."""
        await self._cancel_task()
        if self._down_at is None:
            self._down_at = self._clock() - seconds
        await self._sweep(now=self._down_at + seconds)

    async def _cancel_task(self) -> None:
        task = self._deadman_task
        self._deadman_task = None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.warning("dead-man task ended")

    def _due_at(self, sid: str, manifest: ServiceManifest):
        if manifest.ctl is None or sid in self._done or self._down_at is None:
            return None
        if sid in self._next_try:
            return self._next_try[sid]
        return self._down_at + manifest.ctl.hold_grace_s

    def _backoff(self, sid: str) -> None:
        n = self._tries.get(sid, 0) + 1
        self._tries[sid] = n
        self._next_try[sid] = self._clock() + min(60, 5 * (2 ** (n - 1)))

    async def _deadman_loop(self) -> None:
        while not self._stopped and self._down_at is not None:
            now = self._clock()
            due = [when for when in (self._due_at(sid, m) for sid, m in self._all_routes().items()) if when is not None]
            if not due:
                return
            delay = min(due) - now
            if delay > 0:
                await self._sleep(delay)
            if self._stopped or self._down_at is None:
                return
            await self._sweep(now=self._clock())

    async def _sweep(self, *, now: float) -> None:
        if self._down_at is None or self._stopped:
            return
        for sid, manifest in self._all_routes().items():
            when = self._due_at(sid, manifest)
            if when is None or now < when:
                continue
            try:
                outcome = await self._deadman_one(manifest)
            except Exception:
                logger.warning("dead-man failed for %s", sid)
                outcome = "retry"
            if outcome == "done":
                self._done.add(sid)
                self._next_try.pop(sid, None)
            else:
                self._backoff(sid)

    async def _deadman_one(self, manifest: ServiceManifest) -> str:
        action = (KIND_RULES.get(manifest.kind) or ((), (), ""))[2]
        if not action:
            return "done"
        prefix = self._prefix()
        holder = (self._last_holder.get(manifest.id) or await self._status_holder(manifest)) if prefix else None
        if not holder or not holder.startswith(prefix + ":"):
            return "retry"
        payload: dict[str, Any] = {"holder": holder}
        if action == "/engine/unload":
            payload["wait_s"] = 30
        resp = await self._forward(
            manifest,
            GateRequest(0, "POST", manifest.id, action, headers=[], body=json.dumps(payload).encode("utf-8")),
            force_ctl_auth=True, skip_holder_prefix=True,
        )
        if 200 <= resp.status < 300:
            return "done"
        if resp.status == 409 and await self._is_loading(manifest, resp):
            return "wait"
        return "retry"

    async def _status_holder(self, manifest: ServiceManifest) -> str | None:
        try:
            resp = await self._forward(
                manifest, GateRequest(0, "GET", manifest.id, "/engine/status", headers=[]),
                force_ctl_auth=True, skip_holder_prefix=True,
            )
        except Exception:
            logger.warning("dead-man status failed for %s", manifest.id)
            return None
        if resp.status != 200:
            return None
        try:
            data = json.loads(resp.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        holder = data.get("holder") if isinstance(data, dict) else None
        return holder if isinstance(holder, str) and holder else None

    async def _is_loading(self, manifest: ServiceManifest, resp: GateResponse) -> bool:
        op, present = _json_op(resp.body)
        if present:
            return op == "loading"
        status = await self._forward(
            manifest, GateRequest(0, "GET", manifest.id, "/engine/status", headers=[]),
            force_ctl_auth=True, skip_holder_prefix=True,
        )
        op, present = _json_op(status.body)
        return bool(present and op == "loading")

    def _strip_own_prefix(self, resp: GateResponse) -> GateResponse:
        prefix = self._prefix()
        if not prefix:
            return resp
        try:
            data = json.loads(resp.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return resp
        if not isinstance(data, dict):
            return resp
        holder = data.get("holder")
        mark = prefix + ":"
        if isinstance(holder, str) and holder.startswith(mark):
            data["holder"] = holder[len(mark):]
            return GateResponse(resp.status, resp.headers, json.dumps(data).encode("utf-8"))
        return resp

    async def _forward(self, manifest: ServiceManifest, req: GateRequest, *, force_ctl_auth: bool = False,
                       skip_holder_prefix: bool = False) -> GateResponse:
        path = _normalize_path(req.path)
        local = manifest.local
        if path.startswith("/engine/"):
            if manifest.ctl is None:
                return _err(403, "not allowlisted")
            local = manifest.ctl.local
        need_token = manifest.ctl is not None and (force_ctl_auth or path.startswith("/engine/"))
        try:
            token = self._ctl_token(manifest) if need_token else None
        except (OSError, UnicodeError):
            return _err(503, "control token unavailable")
        headers = self._request_headers(req.headers, token)
        body = req.body or b""
        stored = None
        if manifest.ctl is not None and path in _HOLDER_PATHS and not skip_holder_prefix:
            parsed = _read_holder(body)
            if isinstance(parsed, GateResponse):
                return parsed
            payload, holder = parsed
            prefix = self._prefix()
            if prefix is None:
                return _err(409, "controller not pinned")
            mark = prefix + ":"
            stored = holder if holder.startswith(mark) else mark + holder
            payload["holder"] = stored
            body = json.dumps(payload).encode("utf-8")
            headers["content-type"] = "application/json"
        base = "http://worker-local" if local.uds else local.url
        if not base:
            return _err(502, "service unreachable")
        url = base.rstrip("/") + path
        if req.query:
            url = url + "?" + req.query
        transport = self._transport
        if transport is None and local.uds:
            transport = httpx.AsyncHTTPTransport(uds=local.uds)
        try:
            async with httpx.AsyncClient(transport=transport, timeout=req.timeout_s or 30.0) as client:
                response = await client.request(req.method, url, headers=headers, content=body)
        except httpx.TimeoutException:
            return _err(504, "service timed out")
        except (httpx.HTTPError, OSError):
            return _err(502, "service unreachable")
        if stored is not None and 200 <= response.status_code < 300:
            self._last_holder[manifest.id] = stored
        if 200 <= response.status_code < 300 and _releases(manifest.kind, path):
            self._last_holder.pop(manifest.id, None)
        pairs = [(k, v) for k, v in response.headers.multi_items() if not _drop_resp(k)]
        return GateResponse(response.status_code, pairs, response.content)

    async def handle(self, req: GateRequest) -> GateResponse:
        if req.service == RESERVED_PREFIX or req.service.startswith(RESERVED_PREFIX + "/"):
            return _err(404, "reserved")
        manifest = self._all_routes().get(req.service)
        if manifest is None:
            return _err(404, "no such service")
        path = _normalize_path(req.path)
        if _bad_path(req.path) or _bad_path(path):
            return _err(403, "forbidden path")
        if path.startswith("/engine/") and manifest.ctl is None:
            return _err(403, "not allowlisted")
        if not self._allowed(manifest, req.method, path):
            return _err(403, "not allowlisted")
        holder = None
        if manifest.ctl is not None and path in _HOLDER_PATHS:
            parsed = _read_holder(req.body or b"")
            if isinstance(parsed, GateResponse):
                return parsed
            if self._prefix() is None:
                return _err(409, "controller not pinned")
            holder = parsed[1]
        elif path == "/prompt":
            holder = next((v for k, v in req.headers or [] if k.lower() == HOLDER_HEADER), None)
        if req.service not in self._manifests and not self._may_finish(req.service, req.method, path, holder):
            return _err(404, "no such service")
        status = None
        self._draining.begin(req.service)
        try:
            resp = await self._forward(manifest, req)
            status = resp.status
        finally:
            self._draining.end(req.service, req.method, path, status)
        if req.method.upper() == "GET" and path == "/engine/status":
            resp = self._strip_own_prefix(resp)
        return resp


def build_service_handler(gate: ServiceGate):
    async def handler(req):
        from tinyagentos.worker.link import LinkResponse
        gr = GateRequest(stream=req.stream, method=req.method, service=req.service, path=req.path,
                         query=req.query, headers=req.headers, body=req.body, timeout_s=req.timeout_s)
        res = await gate.handle(gr)
        # A list of pairs keeps a header that arrived twice. LinkResponse carries that list.
        return LinkResponse(status=res.status, headers=res.headers, body=res.body)
    return handler
