"""The blender engine: a render job runs through blender-ctl (tinyagentos/engine_ctl/blender_ctl.py).

blender-ctl holds nothing between jobs, so there is nothing to unload or load
here. ``free`` ends the job that is running, which is how the broker's one way
of giving the card back treats it like any other engine.
"""
from __future__ import annotations

import asyncio
import ipaddress
import urllib.parse

import httpx

from tinyagentos.asset_gen.comfyui_client import FreeResult
from tinyagentos.cluster.worker_link_transport import make_http_client
from tinyagentos.gpu_broker.adapters import Estimate
from tinyagentos.gpu_broker.errors import EngineError
from tinyagentos.gpu_broker.registry import EngineConfigError, EngineSpec

DEFAULT_RENDER_MEMORY_MIB = 8192


# what is asked while a render runs may not hang longer than this: a cancel is obeyed within 10 s
POLL_TIMEOUT_S = 5.0


def _validate_engine_url(name: str, url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme in ("https", "taos-worker"):
        return
    if scheme == "http":
        host = (parsed.hostname or "").lower()
        if host == "localhost":
            return
        try:
            if ipaddress.ip_address(host).is_loopback:
                return
        except ValueError:
            pass
    raise EngineConfigError(
        f"engine {name!r}: plain http URL {url!r} is only allowed for loopback hosts; use https:// or taos-worker://"
    )


class BlenderCtlAdapter:
    def __init__(self, spec: EngineSpec, token: str, *, timeout: float = 120.0):
        _validate_engine_url(spec.name, spec.url)
        self.spec, self.name = spec, spec.name
        self._token, self._timeout = token, timeout
        self.job_id: str | None = None  # the job this adapter started and has not stopped yet

    async def _call(self, method: str, path: str, *, timeout: float | None = None, **kw) -> httpx.Response:
        try:
            async with make_http_client(timeout=timeout or self._timeout) as c:
                r = await c.request(method, f"{self.spec.url}{path}",
                                    headers={"Authorization": f"Bearer {self._token}"}, **kw)
        except EngineError:
            raise  # WorkerUnreachable: keep the worker-named error for the broker
        except httpx.HTTPError as exc:
            raise EngineError(f"{self.name} unreachable: {exc}") from exc
        if r.status_code != 200:
            raise EngineError(f"{self.name} answered {r.status_code}: {r.text[:300]}", r.status_code)
        return r

    async def status(self) -> dict:
        return (await self._call("GET", "/engine/status")).json()

    async def memory_needed(self, job: dict) -> int:
        asked = (job.get("settings") or {}).get("memory_mib")
        return asked or self.spec.memory_mib or DEFAULT_RENDER_MEMORY_MIB

    async def estimate(self, job: dict) -> Estimate:
        return Estimate(load_s=self.spec.load_s if self.spec.load_s is not None else 30.0,
                        run_s=self.spec.run_s if self.spec.run_s is not None else 0.0)

    async def job_state(self, job_id: str) -> dict:
        return (await self._call("GET", f"/jobs/{job_id}", timeout=POLL_TIMEOUT_S)).json()

    async def send_scene(self, job_id: str, path) -> None:
        size = path.stat().st_size

        async def chunks():
            with open(path, "rb") as f:
                while block := await asyncio.to_thread(f.read, 1024 * 1024):
                    yield block

        try:
            async with make_http_client(timeout=self._timeout) as c:
                r = await c.request("PUT", f"{self.spec.url}/jobs/{job_id}/scene", content=chunks(),
                                    headers={"Authorization": f"Bearer {self._token}",
                                             "Content-Length": str(size)})
        except EngineError:
            raise
        except httpx.HTTPError as exc:
            raise EngineError(f"{self.name} unreachable: {exc}") from exc
        if r.status_code != 200:
            raise EngineError(f"{self.name} did not take the scene ({r.status_code}): {r.text[:300]}",
                              r.status_code)

    async def start(self, job_id: str, body: dict) -> None:
        self.job_id = job_id  # before the call: a start that half worked is stopped too
        await self._call("POST", f"/jobs/{job_id}/start", json={"holder": job_id, **body})

    async def frame(self, job_id: str, number: int, limit: int):
        """The finished frame in blocks; more than *limit* bytes is refused."""
        size = 0
        try:
            async with make_http_client(timeout=POLL_TIMEOUT_S) as c:  # per read, not for the whole frame
                async with c.stream("GET", f"{self.spec.url}/jobs/{job_id}/frames/{number}",
                                    headers={"Authorization": f"Bearer {self._token}"}) as r:
                    if r.status_code != 200:
                        raise EngineError(f"{self.name} did not give frame {number} ({r.status_code})",
                                          r.status_code)
                    async for block in r.aiter_bytes(1024 * 1024):
                        size += len(block)
                        if size > limit:
                            # an answer, however wrong: asking again would not help
                            raise EngineError(f"{self.name}: frame {number} is larger than {limit} bytes",
                                              r.status_code)
                        yield block
        except EngineError:
            raise
        except httpx.HTTPError as exc:
            raise EngineError(f"{self.name} unreachable: {exc}") from exc

    async def stop(self) -> None:
        if self.job_id is None:
            return
        r = await self._call("POST", f"/jobs/{self.job_id}/stop", json={"holder": self.job_id})
        data = r.json()
        if isinstance(data, dict) and data.get("state") == "running":
            raise EngineError(f"{self.name} did not stop job {self.job_id} (still running)")
        self.job_id = None

    async def discard(self, job_id: str) -> None:
        """Remove the engine's working copy of a finished job; the controller keeps the scene and frames."""
        await self._call("DELETE", f"/jobs/{job_id}")

    async def free(self, timeout_s: float = 30.0) -> FreeResult:
        try:
            await self.stop()
        except EngineError:
            return FreeResult(confirmed=False, vram_free_before=None, vram_free_after=None)
        return FreeResult(confirmed=True, vram_free_before=None, vram_free_after=None)
