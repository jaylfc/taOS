"""Client for comfy-ctl (tinyagentos/engine_ctl/comfy_ctl.py): start and stop the ComfyUI server."""
from __future__ import annotations

import asyncio
import time

import httpx

from tinyagentos.cluster.worker_link_transport import make_http_client


class CtlError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


class ComfyCtlClient:
    def __init__(self, url: str, token: str, *, poll_s: float = 1.0, timeout: float = 60.0):
        self._url, self._token, self._poll_s, self._timeout = url, token, poll_s, timeout

    async def _call(self, method: str, path: str, body: dict | None = None, ok=(200, 202)) -> httpx.Response:
        try:
            async with make_http_client(timeout=self._timeout) as c:
                r = await c.request(method, f"{self._url}{path}", json=body,
                                    headers={"Authorization": f"Bearer {self._token}"})
        except httpx.HTTPError as exc:
            raise CtlError(f"comfy-ctl unreachable: {exc}") from exc
        if r.status_code not in ok and not (path == "/engine/ready" and r.status_code == 503):
            raise CtlError(f"comfy-ctl {path} answered {r.status_code}: {r.text[:200]}", r.status_code)
        return r

    async def load(self, holder: str, memory_max_mib: int | None = None) -> dict:
        body = {"holder": holder}
        if memory_max_mib is not None:
            body["memory_max_mib"] = memory_max_mib
        return (await self._call("POST", "/engine/load", body)).json()

    async def unload(self, holder: str, wait_s: int = 30) -> dict:
        return (await self._call("POST", "/engine/unload", {"holder": holder, "wait_s": wait_s})).json()

    async def status(self) -> dict:
        return (await self._call("GET", "/engine/status")).json()

    async def wait_ready(self, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while True:
            if (await self._call("GET", "/engine/ready")).status_code == 200:
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(self._poll_s)
