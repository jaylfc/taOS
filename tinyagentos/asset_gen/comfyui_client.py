"""Async ComfyUI API client for offline asset generation.

ComfyUI (https://github.com/comfyanonymous/ComfyUI) exposes a small HTTP API:

  POST {base}/prompt            submit a workflow graph -> {"prompt_id": "..."}
  GET  {base}/history/{id}      poll for completion -> {id: {outputs: {...}}}
  GET  {base}/view?filename=... fetch an output image (raw bytes)
  POST {base}/free              unload models / free memory (confirmed by poll)
  POST {base}/interrupt         stop the running job
  WS   {base}/ws                progress events

This client submits a (already-parameterised) workflow, polls history until the
job produces an image, and fetches that image. It is deliberately *fail-soft*:
ComfyUI is an optional, store-installed backend that is not present in CI or on
GPU-less hosts, so every failure path (unreachable server, timeout, malformed
response, non-image body) is caught and turned into ``None`` rather than raised
at the caller. The route layer maps ``None`` to a clean HTTP response.

The base URL comes from the ``base_url`` argument, else the ``TAOS_COMFYUI_URL``
environment variable, else ``http://127.0.0.1:8188``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import AsyncIterator, Optional
from uuid import uuid4

import httpx
from websockets import connect as ws_connect

from tinyagentos.cluster.worker_link_transport import make_http_client

logger = logging.getLogger(__name__)

DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"


def default_base_url() -> str:
    """Resolve the ComfyUI base URL from the environment, with a local default."""
    return os.environ.get("TAOS_COMFYUI_URL", DEFAULT_COMFYUI_URL)


@dataclass
class ComfyUIResult:
    """A completed ComfyUI generation: the output image bytes + the prompt id."""

    image_bytes: bytes
    prompt_id: str


def _looks_like_image(data: bytes) -> bool:
    """True if *data* starts with a known image magic signature.

    ComfyUI can answer 200 with a JSON/text error body on /view; those bytes
    would otherwise be saved as a ``.png`` and reported as success. Reject any
    body that is not clearly an image so it routes into the fail-soft path.
    """
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
        or data.startswith(b"\xff\xd8\xff")  # JPEG
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")  # WEBP
    )


@dataclass
class FreeResult:
    """Outcome of ``free()``. ``/free`` only sets a flag, so ``confirmed`` is
    true only when a later ``/system_stats`` reading shows VRAM released.
    ``None`` VRAM values mean unknown (server unreachable), never zero."""

    confirmed: bool
    vram_free_before: Optional[int]
    vram_free_after: Optional[int]
    vram_total: Optional[int] = None


@dataclass
class ProgressEvent:
    """``kind`` is progress, done, error or interrupted."""

    kind: str
    value: Optional[int] = None
    max: Optional[int] = None


# VRAM counts as released when free VRAM grew by this much, or when at most
# _IDLE_USED_BYTES is in use (nothing was loaded to release).
_MIN_FREED_BYTES = 512 * 1024**2
_IDLE_USED_BYTES = 1024**3


# Names the job that a prompt belongs to; tinyagentos.worker.service_gate reads it.
HOLDER_HEADER = "x-taos-holder"


class ComfyUIClient:
    """Thin async client for a single ComfyUI server.

    ``timeout`` bounds each individual HTTP call; ``poll_timeout`` bounds the
    total time spent waiting for a submitted workflow to finish (generation can
    take tens of seconds on modest GPUs); ``poll_interval`` is the gap between
    history polls.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        *,
        timeout: float = 30.0,
        poll_timeout: float = 180.0,
        poll_interval: float = 1.0,
    ):
        self.base = (base_url or default_base_url()).rstrip("/")
        self._timeout = timeout
        self._poll_timeout = poll_timeout
        self._poll_interval = poll_interval

    async def generate(self, workflow: dict, *, holder: str = "") -> Optional[ComfyUIResult]:
        """Submit *workflow*, wait for it to finish, and return its first output
        image. Returns ``None`` on any failure (never raises). *holder* names the
        job to a worker's service gate, which does not pass it on to the engine."""
        client_id = uuid4().hex
        try:
            async with make_http_client(timeout=self._timeout) as client:
                submit = await client.post(
                    f"{self.base}/prompt",
                    json={"prompt": workflow, "client_id": client_id},
                    headers={HOLDER_HEADER: holder} if holder else None,
                )
                submit.raise_for_status()
                prompt_id = (submit.json() or {}).get("prompt_id")
                if not prompt_id:
                    logger.warning("ComfyUI /prompt returned no prompt_id")
                    return None

                image_ref = await self._poll_history(client, prompt_id)
                if image_ref is None:
                    return None

                view = await client.get(f"{self.base}/view", params=image_ref)
                view.raise_for_status()
                data = view.content
                if not _looks_like_image(data):
                    logger.warning(
                        "ComfyUI /view returned a non-image body: %s",
                        view.text[:200],
                    )
                    return None
                return ComfyUIResult(image_bytes=data, prompt_id=str(prompt_id))
        except Exception:  # noqa: BLE001 — fail-soft: any error -> None
            logger.warning("ComfyUI generation failed", exc_info=True)
            return None

    async def _vram(self, client: httpx.AsyncClient) -> Optional[tuple[int, int]]:
        """(free, total) VRAM summed over devices from /system_stats, or None."""
        try:
            resp = await client.get(f"{self.base}/system_stats")
            resp.raise_for_status()
            devs = (resp.json() or {}).get("devices") or []
            if not devs:
                return None
            return (sum(int(d["vram_free"]) for d in devs),
                    sum(int(d["vram_total"]) for d in devs))
        except Exception:  # noqa: BLE001
            return None

    async def free(
        self,
        unload_models: bool = True,
        free_memory: bool = True,
        timeout: float = 30.0,
    ) -> FreeResult:
        """Ask ComfyUI to unload models and free memory, then poll
        /system_stats until VRAM is released or *timeout* passes.

        /free returns 200 before memory is actually released, so the result is
        the measured outcome. Never raises."""
        try:
            async with make_http_client(timeout=self._timeout) as client:
                before = await self._vram(client)
                resp = await client.post(
                    f"{self.base}/free",
                    json={"unload_models": unload_models, "free_memory": free_memory},
                )
                resp.raise_for_status()
                deadline = time.monotonic() + timeout
                after = before
                while True:
                    after = await self._vram(client) or after
                    if after is not None and self._released(before, after):
                        return FreeResult(True, before and before[0], after[0], after[1])
                    if time.monotonic() >= deadline:
                        break
                    await asyncio.sleep(self._poll_interval)
                return FreeResult(False, before and before[0], after and after[0],
                                  after and after[1])
        except Exception:  # noqa: BLE001 fail-soft: unknown, not confirmed
            logger.warning("ComfyUI /free failed", exc_info=True)
            return FreeResult(False, None, None)

    @staticmethod
    def _released(before: Optional[tuple[int, int]], after: tuple[int, int]) -> bool:
        if after[1] - after[0] <= _IDLE_USED_BYTES:
            return True
        return before is not None and after[0] - before[0] >= _MIN_FREED_BYTES

    async def interrupt(self) -> bool:
        """POST /interrupt to stop the running job. True when accepted."""
        try:
            async with make_http_client(timeout=self._timeout) as client:
                resp = await client.post(f"{self.base}/interrupt")
                resp.raise_for_status()
                return True
        except Exception:  # noqa: BLE001
            logger.warning("ComfyUI /interrupt failed", exc_info=True)
            return False

    async def progress(
        self, prompt_id: str, client_id: Optional[str] = None
    ) -> AsyncIterator[ProgressEvent]:
        """Yield progress events for *prompt_id* from /ws until it finishes.

        *client_id* must match the one the prompt was submitted with. Binary
        preview frames and other prompts' events are skipped."""
        url = self.base.replace("http", "ws", 1) + f"/ws?clientId={client_id or uuid4().hex}"
        async with ws_connect(url) as ws:
            async for frame in ws:
                if isinstance(frame, (bytes, bytearray)):
                    continue
                try:
                    msg = json.loads(frame)
                except ValueError:
                    continue
                data = msg.get("data") or {}
                if data.get("prompt_id", prompt_id) != prompt_id:
                    continue
                kind = msg.get("type")
                if kind == "progress":
                    yield ProgressEvent("progress", data.get("value"), data.get("max"))
                elif kind == "executing" and data.get("node") is None:
                    yield ProgressEvent("done")
                    return
                elif kind in ("execution_error", "execution_interrupted"):
                    yield ProgressEvent("error" if kind == "execution_error" else "interrupted")
                    return

    async def _poll_history(
        self, client: httpx.AsyncClient, prompt_id: str
    ) -> Optional[dict]:
        """Poll /history/{id} until the job produces an image, then return the
        {filename, subfolder, type} ref for /view. Returns ``None`` on timeout
        or when the job finished without an image."""
        deadline = time.monotonic() + self._poll_timeout
        while time.monotonic() < deadline:
            resp = await client.get(f"{self.base}/history/{prompt_id}")
            resp.raise_for_status()
            entry = (resp.json() or {}).get(prompt_id)
            if entry:
                ref = _first_image_ref(entry.get("outputs") or {})
                if ref is not None:
                    return ref
                # The job is in history but yielded no image: it is done and
                # failed, so stop polling rather than spin to the deadline.
                logger.warning("ComfyUI job %s finished with no image", prompt_id)
                return None
            await asyncio.sleep(self._poll_interval)
        logger.warning("ComfyUI history poll timed out for %s", prompt_id)
        return None


def _first_image_ref(outputs: dict) -> Optional[dict]:
    """Return the first output image's {filename, subfolder, type} ref, or None.

    ``outputs`` is ``{node_id: {"images": [{filename, subfolder, type}, ...]}}``.
    """
    for node in outputs.values():
        for image in node.get("images") or []:
            filename = image.get("filename")
            if filename:
                return {
                    "filename": filename,
                    "subfolder": image.get("subfolder", ""),
                    "type": image.get("type", "output"),
                }
    return None
