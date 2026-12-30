from __future__ import annotations

import asyncio
import collections
import logging
import os
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

from tinyagentos.mcp.registry import MCPServerStore

logger = logging.getLogger(__name__)

# How much we pull off a child's pipe per read.  Both pipes are read in
# fixed-size chunks rather than with `async for line in reader`, because that
# iterator raises ValueError as soon as a single line exceeds StreamReader's
# 64 KiB limit — which would kill the drain task and re-open the very deadlock
# the drain exists to close.  A JSON-RPC frame on a stdio-transport server is
# one line and routinely larger than that.
_READ_CHUNK = 65536

# A run of bytes this long with no newline is flushed to the log buffer as its
# own entry, so a child emitting an unbounded newline-free stream cannot grow
# the partial-line buffer without limit.
_MAX_PARTIAL_LINE = 65536


async def _iter_lines(reader: asyncio.StreamReader) -> AsyncIterator[str]:
    """Yield decoded lines from `reader` with no per-line size limit."""
    buf = bytearray()
    while True:
        chunk = await reader.read(_READ_CHUNK)
        if not chunk:
            break
        buf.extend(chunk)
        while True:
            nl = buf.find(b"\n")
            if nl < 0:
                break
            line = bytes(buf[:nl])
            del buf[: nl + 1]
            yield line.decode(errors="replace").rstrip()
        if len(buf) >= _MAX_PARTIAL_LINE:
            yield bytes(buf).decode(errors="replace").rstrip()
            buf.clear()
    if buf:
        yield bytes(buf).decode(errors="replace").rstrip()


def _merged_env(config: dict | None) -> dict[str, str] | None:
    """Return the child environment implied by a server's stored config.

    ``None`` means "inherit the controller's environment" (the previous
    behaviour, and still the default for every server with no ``env`` block).
    An ``env`` mapping is merged *over* ``os.environ`` — never used to replace
    it — so a manifest can add ``FOO=bar`` without stripping ``PATH`` and
    silently breaking an ``npx``/``uvx`` launch command.

    The per-key type filter is not redundant with the manifest model's
    ``dict[str, str]``: ``config`` here is the JSON column of ``mcp_servers``,
    which the ``PUT /api/mcp/servers/{id}/config`` route writes from an
    unvalidated ``dict`` body, so a non-string value can reach this function.
    """
    if not isinstance(config, dict):
        return None
    extra = config.get("env")
    if not isinstance(extra, dict) or not extra:
        return None
    merged = dict(os.environ)
    for key, value in extra.items():
        if isinstance(key, str) and isinstance(value, str):
            merged[key] = value
    return merged


@dataclass
class ServerProcess:
    process: asyncio.subprocess.Process
    transport: str
    log_buffer: collections.deque = field(
        default_factory=lambda: collections.deque(maxlen=1000)
    )
    started_at: float = field(default_factory=time.time)
    stderr_task: asyncio.Task | None = None
    stdout_task: asyncio.Task | None = None
    next_idx: int = 0


def _secret_prefix(server_id: str) -> str:
    """Secrets-store name prefix for a server's operator-supplied env vars.

    ``PUT /api/mcp/servers/{id}/env`` writes ``mcp:<id>:<VAR>``; the same
    prefix selects them for launch-time injection and for uninstall cleanup.
    """
    return f"mcp:{server_id}:"


class MCPSupervisor:
    def __init__(self, store: MCPServerStore, catalog, notif_store, secrets_store=None) -> None:
        self._store = store
        self._catalog = catalog
        self._notif_store = notif_store
        self._secrets_store = secrets_store
        self._processes: dict[str, ServerProcess] = {}

    async def start(self, server_id: str) -> bool:
        if server_id in self._processes:
            return True

        server = await self._store.get_server(server_id)
        if server is None:
            logger.error("mcp start: server %s not found in store", server_id)
            return False

        cmd = self._resolve_cmd(server_id, server)
        if not cmd:
            logger.error("mcp start: no launch command for %s", server_id)
            return False

        # A marketplace-installed server may declare non-secret environment
        # defaults in its registry manifest (and requires others, e.g. an API
        # token, to be supplied by the operator).  Merge them over the
        # controller's own environment rather than replacing it — replacing it
        # strips PATH, so `npx`/`uvx`-based servers would not resolve.
        env = _merged_env(server.get("config"))
        # Operator-supplied secrets (``PUT /api/mcp/servers/{id}/env`` writes
        # ``mcp:<id>:<VAR>``) are injected here, over the manifest defaults: a
        # secret the operator set must win over a placeholder the manifest
        # shipped, and ``config["env"]`` alone must never be the only path —
        # its values are readable by any signed-in member (see
        # ``redact_config_env``), so it cannot carry a live credential.
        secret_env = await self._secret_env(server_id)
        if secret_env:
            if env is None:
                env = dict(os.environ)
            env.update(secret_env)

        # A stored ``cwd`` key (written by the npm installer for its app dir)
        # makes the child spawn there instead of in the controller's working
        # directory: ``npm exec --prefix <dir> -- <package>`` resolves a
        # scoped package's bin only inside the prefix, so launching it from
        # anywhere else exits 127 (CodeRabbit PR #4878). A non-string or a
        # missing dir is ignored rather than failing the start.
        cwd = None
        config = server.get("config")
        if isinstance(config, dict):
            candidate = config.get("cwd")
            if isinstance(candidate, str) and candidate and Path(candidate).is_dir():
                cwd = candidate

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                cwd=cwd,
            )
        except Exception as exc:
            logger.exception("mcp start: failed to spawn %s", server_id)
            await self._store.mark_stopped(server_id, error=str(exc))
            return False

        sp = ServerProcess(process=proc, transport=server["transport"])
        self._processes[server_id] = sp

        sp.stderr_task = asyncio.create_task(
            self._drain_stderr(server_id, sp),
            name=f"mcp-stderr-{server_id}",
        )
        # stdout is piped too, so it MUST have a reader.  Without one the child
        # blocks in write() as soon as the OS pipe buffer fills and never makes
        # progress again, while mark_running()/get_status() keep reporting it
        # healthy — a hang indistinguishable from a working server.  For a
        # stdio-transport server stdout is the JSON-RPC channel, so that is the
        # primary data path, not an edge case.
        sp.stdout_task = asyncio.create_task(
            self._drain_stdout(server_id, sp),
            name=f"mcp-stdout-{server_id}",
        )

        await self._store.mark_running(server_id, proc.pid)
        logger.info("mcp: started %s pid=%s", server_id, proc.pid)
        return True

    async def _secret_env(self, server_id: str) -> dict[str, str]:
        """Operator-supplied env vars for *server_id* (``mcp:<id>:<VAR>``).

        Read at launch so a token set through ``PUT /servers/{id}/env`` reaches
        the child process.  A secrets-store failure yields no secrets rather
        than failing the start — the child then runs with manifest defaults,
        and the missing-variable failure (if any) surfaces in its own stderr,
        not as a controller 500.
        """
        if self._secrets_store is None:
            return {}
        prefix = _secret_prefix(server_id)
        try:
            all_secrets = await self._secrets_store.list()
        except Exception:
            logger.exception("mcp start: could not read secrets for %s", server_id)
            return {}
        secret_env: dict[str, str] = {}
        for secret in all_secrets:
            name = secret.get("name", "")
            if name.startswith(prefix):
                value = secret.get("value", "")
                if isinstance(value, str):
                    secret_env[name[len(prefix):]] = value
        return secret_env

    async def stop(self, server_id: str, timeout: float = 10.0) -> bool:
        sp = self._processes.get(server_id)
        if sp is None:
            return False

        proc = sp.process
        try:
            proc.send_signal(signal.SIGTERM)
        except ProcessLookupError:
            pass

        try:
            await asyncio.wait_for(proc.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()

        exit_code = proc.returncode
        for task in (sp.stderr_task, sp.stdout_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        self._processes.pop(server_id, None)
        await self._store.mark_stopped(server_id, exit_code=exit_code)
        logger.info("mcp: stopped %s exit_code=%s", server_id, exit_code)
        return True

    async def restart(self, server_id: str) -> bool:
        await self.stop(server_id)
        return await self.start(server_id)

    async def uninstall(self, server_id: str) -> dict:
        await self.stop(server_id)

        attachments = await self._store.list_attachments(server_id)
        agents_affected = list({
            a["scope_id"] for a in attachments
            if a["scope_kind"] == "agent" and a["scope_id"]
        })

        secrets_dropped = 0
        if self._secrets_store is not None:
            try:
                prefix = _secret_prefix(server_id)
                all_secrets = await self._secrets_store.list()
                for s in all_secrets:
                    if s["name"].startswith(prefix):
                        await self._secrets_store.delete(s["name"])
                        secrets_dropped += 1
            except Exception:
                logger.exception("mcp uninstall: error cleaning secrets for %s", server_id)

        await self._store.delete_server(server_id)
        return {"agents_affected": agents_affected, "env_secrets_dropped": secrets_dropped}

    async def stop_all(self) -> None:
        sids = list(self._processes.keys())
        if not sids:
            return
        results = await asyncio.gather(
            *(self.stop(sid) for sid in sids),
            return_exceptions=True,
        )
        for sid, result in zip(sids, results):
            if isinstance(result, Exception):
                logger.error("mcp stop failed for %s: %s", sid, result)

    def logs(self, server_id: str, since_idx: int = 0, limit: int = 200) -> list[dict]:
        sp = self._processes.get(server_id)
        if sp is None:
            return []
        buf = list(sp.log_buffer)
        return buf[since_idx : since_idx + limit]

    async def stream_logs(self, server_id: str) -> AsyncIterator[dict]:
        sp = self._processes.get(server_id)
        if sp is None:
            return

        seen = sp.next_idx
        while (now := self._processes.get(server_id)) is not None:
            if now is not sp:  # restarted: its lines are counted from 0 again
                sp, seen = now, 0
            # by number, not by place: a full buffer keeps its length
            fresh = [entry for entry in sp.log_buffer if entry["idx"] >= seen]
            for entry in fresh:
                yield entry
            if fresh:
                seen = fresh[-1]["idx"] + 1
            await asyncio.sleep(0.2)

    def get_status(self, server_id: str) -> dict:
        sp = self._processes.get(server_id)
        if sp is None:
            return {"running": False, "pid": None, "uptime_s": None, "log_count": 0}
        return {
            "running": True,
            "pid": sp.process.pid,
            "uptime_s": time.time() - sp.started_at,
            "log_count": len(sp.log_buffer),
        }

    def _resolve_cmd(self, server_id: str, server: dict) -> list[str] | None:
        config = server.get("config", {})
        cmd = config.get("cmd")
        if cmd:
            return cmd if isinstance(cmd, list) else [cmd]
        try:
            if self._catalog is not None:
                manifest = self._catalog.get(server_id)
                if manifest:
                    lifecycle = getattr(manifest, "lifecycle", {})
                    start_cmd = lifecycle.get("start") or lifecycle.get("cmd")
                    if start_cmd:
                        return start_cmd if isinstance(start_cmd, list) else [start_cmd]
        except Exception:
            pass
        return None

    async def _drain_stdout(self, server_id: str, sp: ServerProcess) -> None:
        """Read the child's stdout so it can never block on a full pipe buffer.

        Until the JSON-RPC layer is wired the frames land in the same ring
        buffer as stderr — the MCP app's Logs tab is specified as a live
        stdout/stderr tail — tagged with ``stream`` so a reader can tell the
        two apart.  Teardown stays in `_drain_stderr`: a child that closes
        stdout early is still alive, and cancelling here would restore the
        deadlock.
        """
        assert sp.process.stdout is not None
        try:
            async for line in _iter_lines(sp.process.stdout):
                entry = {
                    "idx": sp.next_idx,
                    "ts": time.time(),
                    "level": "info",
                    "stream": "stdout",
                    "line": line,
                }
                sp.next_idx += 1
                sp.log_buffer.append(entry)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("mcp stdout drain error for %s", server_id)

    async def _drain_stderr(self, server_id: str, sp: ServerProcess) -> None:
        assert sp.process.stderr is not None
        try:
            async for line in _iter_lines(sp.process.stderr):
                level = "error" if any(
                    kw in line.lower() for kw in ("error", "exception", "traceback", "fatal")
                ) else "info"
                entry = {
                    "idx": sp.next_idx,
                    "ts": time.time(),
                    "level": level,
                    "stream": "stderr",
                    "line": line,
                }
                sp.next_idx += 1
                sp.log_buffer.append(entry)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("mcp stderr drain error for %s", server_id)
        finally:
            if server_id in self._processes:
                exit_code = sp.process.returncode
                self._processes.pop(server_id, None)
                await self._store.mark_stopped(server_id, exit_code=exit_code)
