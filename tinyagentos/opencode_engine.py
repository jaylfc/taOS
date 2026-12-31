"""The program the taOS Agent runs on: taOS fetches it itself, once per version.

The version and its checksums stand here; nothing from a request or a setting gets
into the address or the path. The download runs in the background, never in a chat.
"""
from __future__ import annotations

import asyncio
import logging
import os
import platform
import shutil
import tarfile
import time
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_bytes
from tinyagentos.installers.download_installer import download_file
from tinyagentos.task_utils import _create_supervised_task

logger = logging.getLogger(__name__)

VERSION = "1.19.6"
_ASSET_BY_MACHINE = {
    "x86_64": ("opencode-linux-x64-baseline.tar.gz", "8443113b3f3dfebf8b0fa91c4377e5519a62b9231732d9344a5df001e4a852b3"),
    "aarch64": ("opencode-linux-arm64.tar.gz", "5b68c1f4c5e75b4134e664cc8f36d634d64208d4fcfe5bcf3b48bab699c2dbac"),
}
_MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
_MIN_FREE_BYTES = 600 * 1024 * 1024
_RETRY_DELAYS = (60, 300, 1800, 21600)

_state: dict = {"state": "idle", "reason": None, "percent": None, "next_retry_at": 0.0, "attempt": 0}
_lock_obj: asyncio.Lock | None = None
_inflight: asyncio.Future | None = None
_running: set[asyncio.Task] = set()
_wake: asyncio.Event | None = None      # set by Repair: do not wait for the next try


def _get_lock() -> asyncio.Lock:
    global _lock_obj
    if _lock_obj is None:
        _lock_obj = asyncio.Lock()
    return _lock_obj


def _reset_state_for_tests() -> None:
    global _lock_obj, _inflight, _wake
    _state.update({"state": "idle", "reason": None, "percent": None, "next_retry_at": 0.0, "attempt": 0})
    _lock_obj = _inflight = _wake = None


def _asset_for_machine() -> tuple[str, str] | None:
    return _ASSET_BY_MACHINE.get(platform.machine())


def _download_url() -> str | None:
    asset = _asset_for_machine()
    if not asset:
        return None
    return f"https://github.com/anomalyco/opencode/releases/download/v{VERSION}/{asset[0]}"


def _expected_sha256() -> str | None:
    asset = _asset_for_machine()
    return asset[1] if asset else None


def engine_path(data_dir: Path | str) -> Path:
    return Path(data_dir) / "engines" / "opencode" / VERSION / "opencode"


def _usable(target: Path) -> bool:
    return target.is_file() and os.access(target, os.X_OK)


def _free_bytes(path: Path) -> int:
    target = path if path.exists() else path.parent
    target.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(target).free


def engine_state() -> dict:
    return {"state": _state["state"], "reason": _state["reason"], "percent": _state["percent"]}


def _set_state(state: str, *, reason: str | None = None, percent: int | None = None) -> None:
    _state["state"], _state["reason"], _state["percent"] = state, reason, percent


def _fail_reason(exc: Exception) -> str:
    msg = str(exc).lower()
    name = type(exc).__name__.lower()
    if isinstance(exc, (tarfile.TarError, ValueError)) or "sha256" in msg or "damaged" in msg or "member" in msg:
        return "damaged"
    if "no space" in msg or "not enough free space" in msg or (isinstance(exc, OSError) and getattr(exc, "errno", None) == 28):
        return "room"
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or any(s in msg for s in ("network", "connection", "resolve", "ssl", "http")) or "download" in name or "http" in name:
        return "network"
    if "unsupported" in msg:
        return "unsupported"
    return "network"


def _check_free_space(target: Path) -> None:
    if _free_bytes(target.parent) < _MIN_FREE_BYTES:
        raise OSError("not enough free space to set up the agent")


def _extract_opencode(archive_path: Path, target: Path) -> None:
    with tarfile.open(archive_path, "r:gz") as tf:
        member = next((m for m in tf.getmembers() if m.name == "opencode"), None)
        if member is None:
            raise ValueError("damaged archive: missing opencode member")
        if not member.isfile() or member.islnk() or member.issym():
            raise ValueError("damaged archive: opencode member is not a regular file")
        src = tf.extractfile(member)
        if src is None:
            raise ValueError("damaged archive: cannot read opencode member")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp-{os.getpid()}-{time.time_ns()}")
        try:
            with src:
                data = src.read()
            atomic_write_bytes(tmp, data, mode=0o700)
            os.replace(tmp, target)
            os.chmod(target, 0o700)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
    for p in (target.parent, target.parent.parent, target.parent.parent.parent):
        try:
            p.chmod(0o700)
        except OSError:
            pass


async def ensure_engine(data_dir: Path | str) -> Path:
    data_dir = Path(data_dir)
    target = engine_path(data_dir)
    if _usable(target):
        _set_state("ready")
        return target
    asset = _asset_for_machine()
    if asset is None:
        _set_state("failed", reason="unsupported")
        raise RuntimeError("unsupported")
    url = _download_url()
    sha = _expected_sha256()
    if not url or not sha:
        _set_state("failed", reason="unsupported")
        raise RuntimeError("unsupported")

    global _inflight
    async with _get_lock():
        if _usable(target):
            _set_state("ready")
            return target
        if _inflight is not None and not _inflight.done():
            fut = _inflight
        else:
            if _state["state"] == "failed" and time.monotonic() < float(_state.get("next_retry_at") or 0.0):
                raise RuntimeError(_state.get("reason") or "failed")
            fut = asyncio.get_running_loop().create_future()
            _inflight = fut

            async def _do() -> None:
                archive_tmp = target.with_name(f".download-{os.getpid()}-{time.time_ns()}.tar.gz")
                try:
                    _check_free_space(target)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    _set_state("downloading", percent=0)

                    def on_progress(downloaded: int, total: int) -> None:
                        pct = int(downloaded * 100 / total) if total else 0
                        _state["percent"] = max(0, min(100, pct))

                    await download_file(url, archive_tmp, sha, on_progress=on_progress)
                    if archive_tmp.stat().st_size > _MAX_DOWNLOAD_BYTES:
                        raise ValueError("damaged archive: too large")
                    await asyncio.to_thread(_extract_opencode, archive_tmp, target)
                    _set_state("ready")
                    if not fut.done():
                        fut.set_result(target)
                except Exception as exc:
                    reason = _fail_reason(exc)
                    logger.warning("opencode engine setup failed (%s)", reason, exc_info=True)
                    _set_state("failed", reason=reason)
                    _schedule_retry()
                    try:
                        if target.exists():
                            target.unlink()
                    except OSError:
                        pass
                    if not fut.done():
                        fut.set_exception(exc)
                finally:
                    try:
                        if archive_tmp.exists():
                            archive_tmp.unlink()
                    except OSError:
                        pass

            task = asyncio.create_task(_do())
            _running.add(task)               # the loop alone does not keep a task alive
            task.add_done_callback(_running.discard)
    return await asyncio.shield(fut)


def _schedule_retry() -> None:
    attempt = int(_state.get("attempt") or 0)
    _state["attempt"] = attempt + 1
    _state["next_retry_at"] = time.monotonic() + _RETRY_DELAYS[min(attempt, len(_RETRY_DELAYS) - 1)]


def note_engine_healthy(data_dir: Path | str) -> None:
    """The agent answered: only now the folders of other versions may go."""
    _set_state("ready")
    if not _usable(engine_path(data_dir)):
        return
    for child in engine_path(data_dir).parent.parent.iterdir():
        if child.is_dir() and not child.is_symlink() and child.name != VERSION:
            shutil.rmtree(child, ignore_errors=True)


async def _keep_trying(data_dir: Path | str) -> None:
    global _wake
    _wake = asyncio.Event()
    while True:
        try:
            await ensure_engine(data_dir)
            return
        except Exception:                    # logged and put into the state by ensure_engine
            if _state["reason"] == "unsupported":
                return
        try:
            await asyncio.wait_for(_wake.wait(), max(1.0, _state["next_retry_at"] - time.monotonic()))
        except asyncio.TimeoutError:
            pass
        _wake.clear()


def start_engine_background(app_state, *, now: bool = False) -> None:
    """See to it that the engine gets here; returns at once.

    One task per controller, with longer and longer pauses after a failure.
    ``now`` (Repair) ends the pause; a running download is left alone.
    """
    data_dir = getattr(app_state, "data_dir", None)
    if not data_dir:
        return
    if _usable(engine_path(data_dir)):
        _set_state("ready")
        return
    task = getattr(app_state, "taos_opencode_engine_task", None)
    asleep = task is not None and not task.done()
    if _state["state"] == "downloading" or (asleep and not now):
        return
    _state.update({"next_retry_at": 0.0, "attempt": 0})
    _set_state("downloading", percent=0)     # what the caller tells the person next
    if asleep and _wake is not None:
        _wake.set()
        return
    tasks = getattr(app_state, "_background_tasks", None)
    app_state.taos_opencode_engine_task = _create_supervised_task(
        _keep_trying(data_dir), tasks if tasks is not None else _running)
