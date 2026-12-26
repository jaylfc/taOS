"""Worker-side service gate for taos-worker:// forwarded requests."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx

from tinyagentos.worker.service_manifest import ServiceManifest

logger = logging.getLogger(__name__)

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade",
    "host", "content-length",
}
RESERVED_PREFIX = "_worker"
RECONNECT_GRACE_S_DEFAULT = 25


def _bad_path(raw: str) -> bool:
    # raw and decoded checks
    for s in (raw, unquote(raw)):
        low = s.lower()
        if ".." in low or "%2e" in low or "%2f" in low or "\\" in low:
            return True
        # also catch encoded backslash
        if "%5c" in low:
            return True
    return False


def _normalize_path(path: str) -> str:
    if not path.startswith("/"):
        path = "/" + path
    return path


def _match_allowlist(kind: str, method: str, path: str, allowlist: list[dict]) -> bool:
    rules = allowlist or DEFAULT_ALLOWLISTS.get(kind, [])
    for rule in rules:
        m = rule.get("method", "*").upper()
        pat = rule.get("path", "")
        if m not in ("*", method.upper()):
            continue
        if pat.endswith("*"):
            if path.startswith(pat[:-1]):
                return True
        elif path == pat:
            return True
    return False


DEFAULT_ALLOWLISTS: dict[str, list[dict]] = {
    "comfyui": [
        {"method": "POST", "path": "/prompt"},
        {"method": "GET", "path": "/history"},
        {"method": "GET", "path": "/history/*"},
        {"method": "GET", "path": "/view"},
        {"method": "POST", "path": "/free"},
        {"method": "POST", "path": "/interrupt"},
        {"method": "GET", "path": "/system_stats"},
        {"method": "GET", "path": "/object_info"},
        {"method": "GET", "path": "/object_info/*"},
    ],
    "comfy-ctl": [
        {"method": "GET", "path": "/engine/status"},
        {"method": "GET", "path": "/engine/ready"},
        {"method": "POST", "path": "/engine/load"},
        {"method": "POST", "path": "/engine/unload"},
        {"method": "POST", "path": "/engine/renew"},
    ],
    "strata-ctl": [
        {"method": "GET", "path": "/engine/status"},
        {"method": "GET", "path": "/engine/ready"},
        {"method": "POST", "path": "/engine/load"},
        {"method": "POST", "path": "/engine/unload"},
        {"method": "POST", "path": "/engine/renew"},
    ],
    "openai": [
        {"method": "GET", "path": "/v1/models"},
        {"method": "POST", "path": "/v1/*"},
        {"method": "GET", "path": "/v1/*"},
    ],
}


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
    def __init__(self, manifests: list[ServiceManifest], *, worker_name: str, controller_fingerprint: str,
                 transport: httpx.AsyncBaseTransport | None = None, reconnect_grace_s: int = RECONNECT_GRACE_S_DEFAULT):
        self._manifests = {m.id: m for m in manifests}
        self._worker_name = worker_name
        self._fp = (controller_fingerprint or "")[:16] or "unknown"
        self._transport = transport
        self._reconnect_grace_s = reconnect_grace_s
        self._last_holder: dict[str, str] = {}
        self._link_down_at: float | None = None
        self._deadman_done: set[str] = set()
        for m in manifests:
            if m.hold_grace_s <= reconnect_grace_s:
                raise ValueError("hold_grace_s must be greater than reconnect_grace_s")

    def _prefix_holder(self, holder: str) -> str:
        prefix = f"{self._fp}:"
        if holder.startswith(prefix):
            return holder
        return prefix + holder

    def _is_hop_by_hop(self, name: str) -> bool:
        lk = name.lower()
        return lk in HOP_BY_HOP or lk.startswith("proxy-")

    def _headers_for_forward(self, headers: list, *, ctl_token: str | None) -> dict[str, str]:
        out: dict[str, str] = {}
        for k, v in headers:
            lk = k.lower()
            if self._is_hop_by_hop(lk) or lk == "authorization":
                continue
            out[k] = v
        if ctl_token:
            out["Authorization"] = f"Bearer {ctl_token}"
        return out

    def _ctl_token(self, manifest: ServiceManifest) -> str | None:
        if manifest.ctl is None:
            return None
        token = Path(manifest.ctl.token_file).read_text(encoding="utf-8").strip()
        return token or None

    async def on_link_down(self) -> None:
        if self._link_down_at is None:
            self._link_down_at = time.monotonic()

    async def on_link_up(self) -> None:
        self._link_down_at = None
        self._deadman_done.clear()

    async def on_link_down_for(self, seconds: float) -> None:
        # test/helper hook: simulate elapsed downtime
        if self._link_down_at is None:
            self._link_down_at = time.monotonic() - seconds
        await self.sweep_deadman(now=self._link_down_at + seconds)

    async def sweep_deadman(self, *, now: float | None = None) -> None:
        if self._link_down_at is None:
            return
        now = time.monotonic() if now is None else now
        elapsed = now - self._link_down_at
        for sid, manifest in self._manifests.items():
            if manifest.ctl is None:
                continue
            if elapsed > manifest.hold_grace_s and sid not in self._deadman_done:
                await self._run_deadman(manifest)
                self._deadman_done.add(sid)

    async def _run_deadman(self, manifest: ServiceManifest) -> None:
        holder = self._last_holder.get(manifest.id)
        if not holder:
            holder = await self._fetch_status_holder(manifest)
        if not holder:
            # no known holder to safely unload; do nothing (avoid fake holder)
            logger.warning("dead-man: no holder known for %s; skipping unload", manifest.id)
            return
        action = "/engine/unload" if manifest.kind == "comfy-ctl" else "/engine/load"
        body_obj: dict[str, Any] = {"holder": holder}
        if action == "/engine/unload":
            body_obj["wait_s"] = 30
        body = json.dumps(body_obj).encode("utf-8")
        req = GateRequest(stream=0, method="POST", service=manifest.id, path=action,
                          headers=[], body=body)
        await self._forward(manifest, req, force_ctl_auth=True, skip_holder_prefix=True)

    async def _fetch_status_holder(self, manifest: ServiceManifest) -> str | None:
        if manifest.ctl is None:
            return None
        try:
            resp = await self._forward(manifest, GateRequest(0, "GET", manifest.id, "/engine/status", headers=[]),
                                       force_ctl_auth=True, skip_holder_prefix=True)
            if resp.status == 200:
                data = json.loads(resp.body.decode("utf-8"))
                h = data.get("holder")
                return h if isinstance(h, str) and h else None
        except Exception:
            logger.warning("dead-man: failed to read holder for %s", manifest.id, exc_info=True)
        return None

    async def _forward(self, manifest: ServiceManifest, req: GateRequest, *, force_ctl_auth: bool = False,
                       skip_holder_prefix: bool = False) -> GateResponse:
        path = _normalize_path(req.path)
        uds = manifest.local.uds
        target = "http://worker-local" if uds else manifest.local.url
        assert target is not None
        url = target.rstrip("/") + path
        if req.query:
            url = url + "?" + req.query
        ctl_token = self._ctl_token(manifest) if (manifest.ctl is not None and (force_ctl_auth or path.startswith("/engine/"))) else None
        headers = self._headers_for_forward(req.headers, ctl_token=ctl_token)
        body = req.body
        if manifest.ctl is not None and path in ("/engine/load", "/engine/unload", "/engine/renew") and not skip_holder_prefix:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except Exception:
                payload = {}
            holder = payload.get("holder")
            if not holder:
                return GateResponse(409, {"content-type": "application/json"}, b'{"error":"holder required"}')
            prefixed = self._prefix_holder(str(holder))
            payload["holder"] = prefixed
            self._last_holder[manifest.id] = prefixed
            body = json.dumps(payload).encode("utf-8")
            headers["content-type"] = "application/json"
        transport = self._transport
        if transport is None and uds:
            transport = httpx.AsyncHTTPTransport(uds=uds)
        async with httpx.AsyncClient(transport=transport, timeout=req.timeout_s or 30.0) as client:
            r = await client.request(req.method, url, headers=headers, content=body)
        # strip hop-by-hop from response too
        resp_headers = [(k, v) for k, v in r.headers.items() if not self._is_hop_by_hop(k)]
        return GateResponse(r.status_code, resp_headers, r.content)

    async def handle(self, req: GateRequest) -> GateResponse:
        if req.service == RESERVED_PREFIX or req.service.startswith(RESERVED_PREFIX + "/"):
            return GateResponse(404, {"content-type": "application/json"}, b'{"error":"reserved"}')
        manifest = self._manifests.get(req.service)
        if manifest is None:
            return GateResponse(404, {"content-type": "application/json"}, b'{"error":"no such service"}')
        path = _normalize_path(req.path)
        if _bad_path(req.path) or _bad_path(path):
            return GateResponse(403, {"content-type": "application/json"}, b'{"error":"forbidden path"}')
        if not _match_allowlist(manifest.kind, req.method, path, manifest.allowlist):
            return GateResponse(403, {"content-type": "application/json"}, b'{"error":"not allowlisted"}')
        # holder fence for ctl ops (except status/ready)
        if manifest.ctl is not None and path in ("/engine/load", "/engine/unload", "/engine/renew"):
            try:
                payload = json.loads((req.body or b"{}").decode("utf-8") or "{}")
            except Exception:
                payload = {}
            if not payload.get("holder"):
                return GateResponse(409, {"content-type": "application/json"}, b'{"error":"holder required"}')
        return await self._forward(manifest, req)


def build_service_handler(gate: ServiceGate):
    async def handler(req):
        from tinyagentos.worker.link import LinkResponse
        gr = GateRequest(stream=req.stream, method=req.method, service=req.service, path=req.path,
                         query=req.query, headers=req.headers, body=req.body, timeout_s=req.timeout_s)
        res = await gate.handle(gr)
        headers = res.headers
        if isinstance(headers, list):
            headers = {k: v for k, v in headers}
        return LinkResponse(status=res.status, headers=headers, body=res.body)
    return handler
