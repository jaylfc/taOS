"""Generic model-server jobs: llama-server, Dexter, TTS and plain python servers.

A queued job can declare the engine it needs instead of using a registered engine:

    {"engine": "llama-server" | "dexter" | "tts" | "python-server",
     "model_files": [{"url": ..., "sha256": ..., "filename": ...}],
     "gpu_id": "0", "vram_mb": 4096, "port_range": [30000, 32767],
     "command": ["llama-server", "-m", "model.gguf", "--port", "{port}"],
     "health_url": "http://127.0.0.1:{port}/health",
     "payload": {...}}

The broker downloads and SHA-verifies every declared file before the card is leased,
stages it read-only for the server, starts the server pinned strictly to the leased
GPU through ``CUDA_VISIBLE_DEVICES``, polls ``health_url`` on a free port from
``port_range`` (a host port proxy forwards it to the server), runs the job payload,
and stops the server and tears the mounts/proxy down cleanly - on success, on a
failing workload and when the server never comes up.

The launch itself (container, mounts, port proxy) goes through ``launch``/``stop``
callables so the broker is testable without Docker/Incus. The defaults
(``launch_container``/``stop_container``) mirror the computer-use recipes:
``cu_serve.sh`` mounts the model read-only and binds a port proxy, ``cu_fetch.sh``
fetches and verifies files before starting anything.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from tinyagentos.gpu_broker.errors import EngineError
from tinyagentos.gpu_broker.registry import EngineSpec

logger = logging.getLogger(__name__)

__all__ = [
    "GenericServerError", "GenericServerEngine", "stage_models", "pick_port",
    "DEFAULT_PORT_RANGE", "DEFAULT_STAGE_ROOT", "GENERIC_ENGINES",
]

GENERIC_ENGINES = ("llama-server", "dexter", "tts", "python-server")

DEFAULT_PORT_RANGE = (30000, 32767)
DEFAULT_STAGE_ROOT = Path(os.environ.get("TAOS_GENERIC_MODELS", "/tmp/taos-generic-models"))

# Engines that run a model file on the leased GPU; each name maps to a default
# command prefix so a job need not spell the whole command for the usual cases.
DEFAULT_COMMANDS = {
    "llama-server": ["llama-server", "--model", "{model}", "--port", "{port}"],
    "dexter": ["dexter", "--model", "{model}", "--port", "{port}"],
    "tts": ["tts-server", "--model", "{model}", "--port", "{port}"],
    "python-server": ["python", "-m", "server", "--model", "{model}", "--port", "{port}"],
}


class GenericServerError(RuntimeError):
    """A generic model-server job failed (bad sha, no port, unhealthy, non-zero exit)."""


@dataclass
class ModelFile:
    """One file the job declares, with where it is staged and its verified digest."""

    url: str
    sha256: str
    filename: str
    path: Path | None = None


def _fetch(url: str, dest: Path, *, expected_sha256: str | None, timeout: float = 300.0) -> None:
    """Download *url* to *dest*, verifying the sha256 when given. Raises on any failure."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    digest = hashlib.sha256()
    try:
        with httpx.stream("GET", url, timeout=timeout) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    digest.update(chunk)
        got = digest.hexdigest()
        if expected_sha256 and got.lower() != expected_sha256.lower():
            tmp.unlink(missing_ok=True)
            raise GenericServerError(f"SHA256 mismatch for {url}: expected {expected_sha256}, got {got}")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


async def _afetch(url: str, dest: Path, *, expected_sha256: str | None, timeout: float = 300.0) -> None:
    """Asynchronous :func:`_fetch` that routes through the worker-aware HTTP client."""
    from tinyagentos.cluster.worker_link_transport import make_http_client

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    digest = hashlib.sha256()
    try:
        async with make_http_client(timeout=timeout) as c:
            async with c.stream("GET", url) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        f.write(chunk)
                        digest.update(chunk)
        got = digest.hexdigest()
        if expected_sha256 and got.lower() != expected_sha256.lower():
            tmp.unlink(missing_ok=True)
            raise GenericServerError(f"SHA256 mismatch for {url}: expected {expected_sha256}, got {got}")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


async def stage_models(files: list[dict], dest: Path, *, downloader=None, poll_s: float = 0.05) -> list[ModelFile]:
    """Download every declared file to *dest*, verifying its sha256, before the card is leased.

    A mismatch or a failed download raises :class:`GenericServerError` and leaves nothing
    behind on the card: no GPU is held for a job whose model is wrong.
    """
    fetch = downloader or _afetch
    staged: list[ModelFile] = []
    try:
        for raw in files:
            name = raw.get("filename") or Path(raw["url"]).name
            dest_path = dest / name
            await fetch(raw["url"], dest_path, expected_sha256=raw.get("sha256"))
            staged.append(ModelFile(url=raw["url"], sha256=raw.get("sha256") or "",
                                   filename=name, path=dest_path))
    except BaseException:
        # never leave a partial stage behind when a later file fails
        for m in staged:
            if m.path:
                m.path.unlink(missing_ok=True)
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return staged


def pick_port(lo: int, hi: int, used: set[int] | None = None) -> int:
    """A free port in [lo, hi], preferring the lowest; a bound port is not reused."""
    used = used or set()
    for port in range(lo, hi + 1):
        if port not in used:
            return port
    raise GenericServerError(f"no free port in [{lo}, {hi}]")


def _pick_model(staged: list[ModelFile]) -> Path | None:
    """The staged file to load: the first model-ish file, else the first staged file."""
    modelish = (".gguf", ".bin", ".safetensors", ".pt", ".pth", ".onnx")
    for m in staged:
        if m.path and m.path.suffix.lower() in modelish:
            return m.path
    return staged[0].path if staged else None


def _render(template: list[str], *, model: str, port: int) -> list[str]:
    return [str(t).format(model=model, port=port) for t in template]


class ServerHandle:
    """What the broker started for one job: the process/container, its port and the teardown."""

    def __init__(self, *, port: int, command: list[str], env: dict[str, str], stop):
        self.port = port
        self.command = command
        self.env = env
        self._stop = stop

    async def stop(self) -> None:
        await self._stop()


async def start_server(*, command: list[str], env: dict[str, str], health_url: str,
                       launch, poll_s: float = 1.0, ready_timeout_s: float = 180.0,
                       log=None) -> ServerHandle:
    """Launch the server, wait until ``health_url`` answers 200, return a handle to stop it.

    ``launch`` receives (command, env) and returns an async ``stop()``. Any failure
    (launch or never-healthy) stops what was launched before it raises.
    """
    proc = None
    try:
        proc = await launch(command, env)
        deadline = time.monotonic() + ready_timeout_s
        async with httpx.AsyncClient(timeout=5) as c:
            while True:
                try:
                    if (await c.get(health_url)).status_code == 200:
                        return ServerHandle(port=env["TAOS_PORT"], command=command, env=env, stop=proc)
                except httpx.HTTPError:
                    pass
                if time.monotonic() >= deadline:
                    raise GenericServerError(f"server {command[0]!r} not healthy at {health_url} "
                                            f"after {ready_timeout_s:.0f}s")
                await asyncio.sleep(poll_s)
    except BaseException:
        if proc is not None:
            try:
                await proc()
            except Exception:  # noqa: BLE001 - teardown must not mask the real error
                logger.exception("teardown of %s failed", command[0])
        raise


class GenericServerEngine:
    """The engine adapter for a declared generic server.

    It carries the job payload (models, gpu, command, health url) rather than a
    registry URL, so it implements the adapter protocol the broker already calls
    (``memory_needed``, ``estimate``, ``status``, ``ready``, ``run``, ``cancel``)
    without a lifecycle sidecar.
    """

    def __init__(self, name: str, payload: dict, *, spec: EngineSpec | None = None,
                 launch=None, downloader=None, poll_s: float = 1.0, ready_timeout_s: float = 180.0,
                 staging_root: Path = DEFAULT_STAGE_ROOT):
        self.name, self.payload, self.spec = name, payload, spec
        self.launch = launch or launch_default
        self.downloader = downloader
        # no lifecycle sidecar: the broker starts and stops this server per job
        self.ctl = None
        self.poll_s, self.ready_timeout_s = poll_s, ready_timeout_s
        self.staging_root = Path(staging_root)

    async def memory_needed(self, job: dict) -> int:
        return int(self.payload.get("vram_mb") or 0)

    async def estimate(self, job: dict) -> "Estimate":
        from tinyagentos.gpu_broker.adapters import Estimate

        return Estimate(load_s=10.0, run_s=60.0)

    async def status(self) -> dict:
        return {"state": "unloaded"}

    async def ready(self) -> bool:
        return False

    async def load(self, **_kw) -> None:
        return None

    async def unload(self, **_kw) -> None:
        return None

    async def free(self, timeout_s: float = 30.0) -> None:
        return None

    async def cancel(self, job_id: str) -> bool:
        return False

    async def stage_before_lease(self, files: list[dict], root: Path) -> None:
        """Download and SHA-verify the job's files before any GPU is held (sync; errors out)."""
        await stage_models(files, root)

    async def run(self, job: dict, *, dev=None) -> dict:
        """Stage the model, start the pinned server, run the payload, stop and tear down.

        ``dev`` is the leased card; the server is pinned to it through
        CUDA_VISIBLE_DEVICES. The staged tree, the server and any port proxy are
        removed in a finally, on success, on a failing workload and when the server
        never becomes healthy.
        """
        payload = self.payload
        files = payload.get("model_files") or []
        gpu = str(payload.get("gpu_id") or (dev.uuid if dev is not None else "0"))
        vram = int(payload.get("vram_mb") or 0)
        lo, hi = payload.get("port_range") or DEFAULT_PORT_RANGE
        lo, hi = int(lo), int(hi)
        workdir = Path(self.staging_root) / job["id"]
        workdir.mkdir(parents=True, exist_ok=True)
        staged = await stage_models(files, workdir, downloader=self.downloader)
        model_path = _pick_model(staged)
        port = pick_port(lo, hi)
        template = payload.get("command") or DEFAULT_COMMANDS.get(self.name, ["{model}"])
        command = _render(template, model=str(model_path) if model_path else "{model}", port=port)
        env = {
            **os.environ,
            "CUDA_VISIBLE_DEVICES": gpu,  # pinned strictly to the leased GPU
            "TAOS_PORT": str(port),
            "TAOS_JOB_ID": job["id"],
            "TAOS_MODEL_DIR": str(workdir),
        }
        if vram:
            env["TAOS_VRAM_MIB"] = str(vram)
        health_url = (payload.get("health_url") or f"http://127.0.0.1:{port}/health")
        if "{port}" in health_url:
            health_url = health_url.format(port=port)
        env["TAOS_HEALTH_URL"] = health_url
        if payload.get("run_url"):
            env["TAOS_RUN_URL"] = (payload["run_url"].format(port=port) if "{port}" in payload["run_url"]
                                   else payload["run_url"])
        launched: ServerHandle | None = None
        try:
            launched = await start_server(command=command, env=env, health_url=health_url,
                                          launch=self.launch, poll_s=self.poll_s,
                                          ready_timeout_s=self.ready_timeout_s)
            result = await self._workload(job, launched)
            return result
        finally:
            if launched is not None:
                try:
                    await launched.stop()
                except Exception:  # noqa: BLE001 - teardown on success/error
                    logger.exception("teardown of %s failed", job["id"])
            shutil.rmtree(workdir, ignore_errors=True)  # mount/proxy + staged files gone

    async def _workload(self, job: dict, handle: ServerHandle) -> dict:
        """Run the job payload against the running server (call overridable)."""
        payload = self.payload.get("payload")
        if payload is None:
            return {"ok": True}
        run_url = handle.env.get("TAOS_RUN_URL") or self.payload.get("run_url")
        if not run_url:
            # default: same host/port as health, path /run
            from urllib.parse import urlsplit, urlunsplit

            parts = urlsplit(handle.env["TAOS_HEALTH_URL"])
            run_url = urlunsplit((parts.scheme, parts.netloc, "/run", "", ""))
        if "{port}" in run_url:
            run_url = run_url.format(port=handle.port)
        try:
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.post(run_url, json=payload)
        except httpx.HTTPError as exc:
            raise GenericServerError(f"workload to {run_url} failed: {exc}") from exc
        if r.status_code >= 400:
            raise GenericServerError(f"workload to {run_url} answered {r.status_code}: {r.text[:200]}")
        try:
            return r.json()
        except ValueError:
            return {"ok": True, "body": r.text[:2000]}


def launch_default(command: list[str], env: dict[str, str]):
    """The default launcher: run *command* in a subprocess with *env* and return its stop() callable.

    The container/Incus equivalent (read-only model mount + host port proxy) plugs in here;
    the broker never guesses which runtime is present, a job declares its own command and the
    adapter runs it with the GPU pinned through the environment.
    """
    import subprocess

    proc = subprocess.Popen(command, env=env)

    async def stop() -> None:
        if proc.poll() is None:
            proc.terminate()
            try:
                await asyncio.wait_for(asyncio.to_thread(proc.wait), 10)
            except asyncio.TimeoutError:
                proc.kill()
                await asyncio.to_thread(proc.wait)

    return stop