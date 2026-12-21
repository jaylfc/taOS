"""Run one Grok Build turn: one headless ``grok`` process, JSON out.

Shared by the per-agent container bridge (this package) and the taOS Agent
harness (:mod:`tinyagentos.grok_build_runtime`). Stdlib only, so it runs in a
bare agent container.

Command line (flags verified against ``grok --help`` of grok 1.0.112)::

    grok --prompt-file <0600 temp file> --verbatim --output-format json
         --cwd <workspace> <permissions> --no-auto-update
         [--model <id>] [--resume <session id>]

The prompt never rides on argv: ``-p`` takes an optional value, so a message
starting with ``-`` would parse as a flag, and argv is visible to every
process in the container. ``--verbatim`` sends the text exactly as given.
``<permissions>``: the container bridge passes :data:`AUTO_APPROVE` (its
agent is the only tenant of its own container, behind the git author guard);
the controller-host harness never auto-approves and passes its own
confinement (:mod:`tinyagentos.grok_build_runtime`). stdin is closed. The child gets a minimal environment: none of
the bridge's TAOS_* tokens, the xAI key only when one is configured.

``--output-format json`` prints one object. Success carries ``text`` (or
``result``) and ``sessionId`` (or ``session_id``); a failure prints
``{"type":"error","message":...}`` and exits 1 (seen on the real binary for
"Not signed in").
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import tempfile
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("grok-build.cli")

#: grok's xAI key env var (legacy alias GROK_CODE_XAI_API_KEY); a login wins.
GROK_KEY_ENV = "XAI_API_KEY"

_STREAM_LIMIT = 16 * 1024 * 1024

#: Container bridge only: approve every tool call (the container is the boundary).
AUTO_APPROVE: tuple[str, ...] = ("--always-approve",)


class GrokBinaryNotFoundError(RuntimeError):
    """The ``grok`` binary is not installed or not reachable."""


@dataclass
class GrokReply:
    ok: bool
    text: str = ""
    session_id: str | None = None
    error: str = ""
    returncode: int = 0
    timed_out: bool = False


def build_argv(binary: str, *, prompt_file: str, workspace: str,
               session_id: str | None = None, model: str | None = None,
               permissions: tuple[str, ...] = AUTO_APPROVE) -> list[str]:
    argv = [binary, "--prompt-file", prompt_file, "--verbatim",
            "--output-format", "json", "--cwd", workspace,
            *permissions, "--no-auto-update"]
    if model:
        argv += ["--model", model]
    if session_id:
        argv += ["--resume", session_id]
    return argv


def child_env(home: str, key: str | None = None) -> dict[str, str]:
    """The whole environment grok gets; nothing of the parent's is inherited
    except PATH, LANG and TZ."""
    env = {
        "HOME": str(home),
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "NO_COLOR": "1",
        "GROK_DISABLE_AUTOUPDATER": "1",
    }
    if os.environ.get("TZ"):
        env["TZ"] = os.environ["TZ"]
    if key:
        env[GROK_KEY_ENV] = key
    return env


def read_key_file(path: str | Path) -> str | None:
    """The XAI_API_KEY value from a ``KEY=value`` env file, or None."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name == GROK_KEY_ENV and value.strip():
            return value.strip()
    return None


def _load_json(stdout: str) -> dict | None:
    try:
        obj = json.loads(stdout)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        pass
    for line in reversed(stdout.splitlines()):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1][:300] if lines else ""


def parse_output(stdout: str, stderr: str, returncode: int) -> GrokReply:
    obj = _load_json(stdout)
    if obj is None:
        why = _last_line(stderr) or _last_line(stdout) or f"grok exited {returncode} with no output"
        return GrokReply(ok=False, error=why, returncode=returncode)
    if obj.get("type") == "error":
        return GrokReply(ok=False, error=str(obj.get("message") or obj.get("error") or "grok error")[:2000],
                         returncode=returncode)
    sid = obj.get("sessionId") or obj.get("session_id")
    sid = sid if isinstance(sid, str) and sid else None
    if obj.get("is_error") or returncode != 0:
        detail = obj.get("error") or obj.get("subtype") or _last_line(stderr) or "grok turn failed"
        return GrokReply(ok=False, error=str(detail)[:2000], session_id=sid, returncode=returncode)
    text = obj.get("text")
    if not isinstance(text, str):
        text = obj.get("result") if isinstance(obj.get("result"), str) else ""
    return GrokReply(ok=True, text=text, session_id=sid, returncode=returncode)


def _kill_group(proc) -> None:
    """SIGKILL grok and every tool process it started (same process group)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


async def run_turn(binary: str, text: str, *, workspace: str, home: str, key: str | None,
                   session_id: str | None = None, model: str | None = None,
                   timeout: float = 1800.0,
                   permissions: tuple[str, ...] = AUTO_APPROVE) -> GrokReply:
    """One grok turn. Never raises for a failed turn; a missing binary raises
    :class:`GrokBinaryNotFoundError`. Neither the key nor the prompt is logged."""
    fd, prompt_file = tempfile.mkstemp(prefix="grok-prompt-")  # 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        argv = build_argv(binary, prompt_file=prompt_file, workspace=workspace,
                          session_id=session_id, model=model, permissions=permissions)
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=workspace, env=child_env(home, key),
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, limit=_STREAM_LIMIT,
                start_new_session=True,  # its own process group: a kill reaches grok's children
            )
        except (FileNotFoundError, PermissionError) as exc:
            raise GrokBinaryNotFoundError(f"grok binary not found ({binary!r})") from exc
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            _kill_group(proc)
            await proc.wait()
            return GrokReply(ok=False, timed_out=True, returncode=-1,
                             error=f"grok turn exceeded {timeout:g}s")
        except asyncio.CancelledError:
            _kill_group(proc)
            await asyncio.shield(proc.wait())  # reap it; no zombie left behind
            raise
        reply = parse_output(out.decode("utf-8", "replace"), err.decode("utf-8", "replace"),
                             proc.returncode or 0)
        if key and key in reply.error:
            reply.error = reply.error.replace(key, "***")
        if not reply.ok:
            logger.warning("grok turn failed (exit %s)", reply.returncode)
        return reply
    finally:
        try:
            os.unlink(prompt_file)
        except FileNotFoundError:
            pass
