"""The program the taOS Agent runs on: taOS fetches it itself, once per version.

The version and its checksums stand here; nothing from a request or a setting gets
into the address or the path. The download runs in the background, never in a chat.
"""
from __future__ import annotations

import asyncio
import errno
import logging
import os
import platform
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_bytes, durable_replace
from tinyagentos.installers.download_installer import download_file
from tinyagentos.task_utils import _create_supervised_task

logger = logging.getLogger(__name__)

VERSION = "1.19.6"
_ASSETS = {     # a program made for one C library does not start on a system with the other (Alpine has musl)
    ("x86_64", "glibc"): ("opencode-linux-x64-baseline.tar.gz", "8443113b3f3dfebf8b0fa91c4377e5519a62b9231732d9344a5df001e4a852b3"),
    ("aarch64", "glibc"): ("opencode-linux-arm64.tar.gz", "5b68c1f4c5e75b4134e664cc8f36d634d64208d4fcfe5bcf3b48bab699c2dbac"),
    ("x86_64", "musl"): ("opencode-linux-x64-baseline-musl.tar.gz", "bc6b0d702163d859161ee8e43ea3f16d1bd43b305ac7ce17742eb01ba72489f3"),
    ("aarch64", "musl"): ("opencode-linux-arm64-musl.tar.gz", "45407388777dfc1894591c9727c169f202ad92c75757038950630a0fbb12ca97"),
}
_MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
_MIN_FREE_BYTES = 600 * 1024 * 1024
_RETRY_DELAYS = (60, 300, 1800, 21600)
_FIRST_RUN_SECONDS = 60   # a busy small computer reads 170 MB from a slow card first
_STALLED_AFTER = 60.0     # seconds without a byte: the download is given up and tried again later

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


def _libc() -> str:
    """Python says "glibc" by name; for musl it depends on its version what it says."""
    return "glibc" if platform.libc_ver()[0] == "glibc" else "musl"


def _asset_for_machine() -> tuple[str, str] | None:
    if platform.system() != "Linux":
        return None                      # the programs above are Linux programs
    return _ASSETS.get((platform.machine(), _libc()))


def _download_url() -> str | None:
    asset = _asset_for_machine()
    if not asset:
        return None
    return f"https://github.com/anomalyco/opencode/releases/download/v{VERSION}/{asset[0]}"


def _expected_sha256() -> str | None:
    asset = _asset_for_machine()
    return asset[1] if asset else None


def engine_path(data_dir: Path | str) -> Path:
    """The machine is part of the name: a data folder moved to another one fetches its own."""
    build = f"{VERSION}-{platform.system()}-{platform.machine()}-{_libc()}".lower()
    return Path(data_dir) / "engines" / "opencode" / build / "opencode"


def _usable(target: Path) -> bool:
    """Only a program that has run once is ever put there. A folder taOS may not enter holds none."""
    try:
        return target.is_file() and os.access(target, os.X_OK)
    except OSError:
        return False


def _starts(program: Path) -> bool:
    for attempt in range(10):
        try:
            done = subprocess.run([str(program), "--version"], capture_output=True, text=True, timeout=_FIRST_RUN_SECONDS)
            break
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            # another program that taOS starts in this very moment can still hold the file open for writing
            if getattr(exc, "errno", None) == errno.ETXTBSY and attempt < 9:
                time.sleep(0.2)
                continue
            logger.warning("the agent's program does not start: %s", exc)
            if isinstance(exc, subprocess.TimeoutExpired) or getattr(exc, "errno", None) in _PASSING:
                raise _Busy("the computer was too busy to start the program") from exc
            return False
    if done.returncode != 0 or VERSION not in done.stdout:
        logger.warning("the agent's program ended with %s: %s", done.returncode, (done.stderr or done.stdout)[-300:])
        return False
    return True


class _DoesNotStart(RuntimeError):
    pass


class _Busy(RuntimeError):
    """The program could not be tried just now; that says nothing about the program."""


# no memory, no free process, too many open files, still held open by another start
_PASSING = {errno.EAGAIN, errno.ENOMEM, errno.EMFILE, errno.ENFILE, errno.ETXTBSY}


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
    if isinstance(exc, _DoesNotStart):
        return "broken"
    if isinstance(exc, _Busy):
        return "busy"
    if isinstance(exc, PermissionError):
        return "access"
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
        with src:
            data = src.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    trial = target.with_name("opencode.new")
    try:
        atomic_write_bytes(trial, data, mode=0o700)
        if not _starts(trial):
            raise _DoesNotStart("the program does not start on this computer")
        durable_replace(trial, target)
    finally:
        trial.unlink(missing_ok=True)
    for p in (target.parent, target.parent.parent, target.parent.parent.parent):
        try:
            p.chmod(0o700)
        except OSError:
            pass


async def _fetch(url: str, dest: Path, sha: str) -> None:
    """The download, given up when nothing arrives any more. A slow line may take its time."""
    heard = time.monotonic()

    def on_progress(downloaded: int, total: int) -> None:
        nonlocal heard
        heard = time.monotonic()
        _state["percent"] = max(0, min(100, int(downloaded * 100 / total) if total else 0))

    task = asyncio.ensure_future(download_file(url, dest, sha, on_progress=on_progress, max_bytes=_MAX_DOWNLOAD_BYTES))
    try:
        while not (await asyncio.wait({task}, timeout=max(0.0, heard + _STALLED_AFTER - time.monotonic())))[0]:
            if time.monotonic() - heard >= _STALLED_AFTER:
                raise TimeoutError("the download stopped")
        task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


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
                    await _fetch(url, archive_tmp, sha)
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
    """taOS's own copy answered: only now the folders of other versions may go."""
    _set_state("ready")
    if not _usable(engine_path(data_dir)):
        return
    current = engine_path(data_dir).parent
    for child in current.parent.iterdir():
        if child.is_dir() and not child.is_symlink() and child.name != current.name:
            shutil.rmtree(child, ignore_errors=True)


async def note_answer(app_state, server) -> None:
    """``server`` answered. Another program than taOS's own copy (TAOS_OPENCODE_BIN) proves nothing about that copy."""
    data_dir = getattr(app_state, "data_dir", None)
    if data_dir and getattr(server, "program", None) == str(engine_path(data_dir)):
        try:
            await asyncio.to_thread(note_engine_healthy, data_dir)
        except OSError:                      # tidying up is no reason to refuse a chat that works
            logger.warning("old versions of the agent's program could not be removed", exc_info=True)


async def _keep_trying(data_dir: Path | str) -> None:
    global _wake
    _wake = asyncio.Event()
    while True:
        try:
            await ensure_engine(data_dir)
            return
        except Exception:                    # logged and put into the state by ensure_engine
            if _state["reason"] in ("unsupported", "broken"):
                return                       # the same download again would change nothing; Repair still tries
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
