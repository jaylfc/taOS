"""Engine adapters (design section 6): Strata via strata-ctl, and ComfyUI.

Both speak plain HTTP through ``httpx`` and never hard-code a URL or token.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx

from tinyagentos.asset_gen.comfyui_client import ComfyUIClient, ComfyUIResult, FreeResult
from tinyagentos.cluster.worker_link_transport import make_http_client
from tinyagentos.gpu_broker.comfy_ctl_client import ComfyCtlClient
from tinyagentos.gpu_broker.errors import EngineError
from tinyagentos.gpu_broker.registry import EngineSpec

__all__ = ["ComfyUIAdapter", "EngineError", "Estimate", "StrataCtlAdapter"]

DEFAULT_COMFY_MEMORY_MIB = 8192


@dataclass
class Estimate:
    load_s: float
    run_s: float


def _estimate(spec: EngineSpec, *, load_s: float, run_s: float) -> Estimate:
    """The engine's configured seconds, each falling back to the adapter's own guess."""
    return Estimate(load_s=spec.load_s if spec.load_s is not None else load_s,
                    run_s=spec.run_s if spec.run_s is not None else run_s)


class StrataCtlAdapter:
    """Strata engine control sidecar (strata-ctl): unload and hold, renew, load, poll."""

    def __init__(self, spec: EngineSpec, token: str, *, poll_s: float = 2.0, timeout: float = 30.0):
        self.spec, self.name = spec, spec.name
        self._token, self._poll_s, self._timeout = token, poll_s, timeout

    async def _call(self, method: str, path: str, body: dict | None = None, ok=(200, 202),
                    timeout: float | None = None) -> httpx.Response:
        # ``timeout`` overrides this call's read limit (tsk-nu7htk point 3): the
        # claim's unload asks for longer than its own wait_s; other calls keep
        # the adapter's own limit.
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        try:
            async with make_http_client(timeout=timeout if timeout is not None else self._timeout) as c:
                r = await c.request(method, f"{self.spec.url}{path}", json=body, headers=headers)
        except EngineError:
            raise  # WorkerUnreachable: keep the worker-named error for the broker
        except httpx.HTTPError as exc:
            raise EngineError(f"{self.name} unreachable: {exc}") from exc
        if r.status_code not in ok and not (path == "/engine/ready" and r.status_code == 503):
            raise EngineError(f"{self.name} {path} answered {r.status_code}: {r.text[:200]}", r.status_code)
        return r

    async def status(self) -> dict:
        return (await self._call("GET", "/engine/status")).json()

    async def ready(self) -> bool:
        return (await self._call("GET", "/engine/ready")).status_code == 200

    async def unload(self, *, holder: str, reason: str, max_hold_s: int, eta_s: float | None = None,
                     wait_s: int = 30, read_timeout_s: float | None = None) -> dict:
        body = {"holder": holder, "reason": reason, "max_hold_s": int(max_hold_s), "wait_s": wait_s}
        if eta_s is not None:
            body["eta_s"] = int(eta_s)
        # This ONE request's read limit is longer than the wait_s it tells
        # strata-ctl to wait (tsk-nu7htk point 3), so an unload that ends exactly
        # in time is not counted failed. Other calls keep their own limit.
        return (await self._call("POST", "/engine/unload", body, timeout=read_timeout_s)).json()

    async def renew(self, *, holder: str, max_hold_s: int | None = None, eta_s: float | None = None) -> dict:
        body: dict = {"holder": holder}
        if max_hold_s is not None:
            body["max_hold_s"] = int(max_hold_s)
        if eta_s is not None:
            body["eta_s"] = int(eta_s)
        return (await self._call("POST", "/engine/renew", body)).json()

    async def load(self, *, holder: str | None = None) -> dict:
        return (await self._call("POST", "/engine/load", {"holder": holder} if holder else {})).json()

    async def wait_ready(self, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while True:
            if await self.ready():
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(self._poll_s)

    async def memory_needed(self, job: dict) -> int | None:
        return self.spec.memory_mib  # None unless configured: the resident size is read from status().card

    async def estimate(self, job: dict) -> Estimate:
        return _estimate(self.spec, load_s=35.0, run_s=0.0)

    async def cancel(self, job_id: str) -> bool:
        return False  # a hold is released by load/renew expiry, not cancelled


class ComfyUIAdapter:
    """ComfyUI server driven through ``ComfyUIClient``."""

    def __init__(self, spec: EngineSpec, *, poll_s: float = 1.0, run_timeout_s: float = 300.0,
                 ctl_token: str | None = None):
        self.spec, self.name = spec, spec.name
        self._poll_s = poll_s
        self._memory_mib = spec.memory_mib if spec.memory_mib is not None else DEFAULT_COMFY_MEMORY_MIB
        # comfy-ctl lifecycle: the server exists only inside the job's swap window.
        # Built when a controller-side token is provided OR ctl_url is a taos-worker://
        # endpoint (where the worker gate injects the token on the device).
        has_ctl_auth = ctl_token is not None or str(spec.ctl_url or "").startswith("taos-worker://")
        self.ctl = ComfyCtlClient(spec.ctl_url, ctl_token, poll_s=poll_s) if (spec.ctl_url and has_ctl_auth) else None
        self.client = ComfyUIClient(spec.url, poll_interval=poll_s, poll_timeout=run_timeout_s)

    async def checkpoints(self) -> list[str]:
        try:
            async with make_http_client(timeout=30) as c:
                r = await c.get(f"{self.spec.url}/object_info/CheckpointLoaderSimple")
                r.raise_for_status()
            names = r.json()["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        except EngineError:
            raise  # WorkerUnreachable: keep the worker-named error for the broker
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise EngineError(f"{self.name} checkpoint list unavailable: {exc}") from exc
        return [n for n in names if isinstance(n, str)]

    async def status(self) -> dict:
        async with make_http_client(timeout=10) as c:
            r = await c.get(f"{self.spec.url}/system_stats")
        return {"state": "ready" if r.status_code == 200 else "failed"}

    async def ready(self) -> bool:
        try:
            return (await self.status())["state"] == "ready"
        except httpx.HTTPError:
            return False

    async def load(self, **_kw) -> None:
        return None  # ComfyUI loads its model on the first prompt

    async def run(self, workflow: dict, *, holder: str = "") -> ComfyUIResult | None:
        return await self.client.generate(workflow, holder=holder)

    async def free(self, timeout_s: float = 30.0) -> FreeResult:
        return await self.client.free(timeout=timeout_s)

    async def memory_needed(self, job: dict) -> int:
        return self._memory_mib

    async def estimate(self, job: dict) -> Estimate:
        return _estimate(self.spec, load_s=15.0, run_s=45.0)

    async def cancel(self, job_id: str) -> bool:
        return await self.client.interrupt()
