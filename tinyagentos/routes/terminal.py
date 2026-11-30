from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import os
import pty
import signal
import struct
import termios

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()
logger = logging.getLogger(__name__)

# Sentinel the gate returns for an allowed caller with no user to name (the
# host local token before onboarding, when there is no primary user yet).
_NO_USER = ""


def _ws_session_user_id(websocket: WebSocket) -> str | None:
    """Return the user_id from the session cookie, or None if invalid/missing.

    Called before websocket.accept() so an unauthenticated connection is
    rejected without spawning any process.
    """
    auth_mgr = websocket.app.state.auth
    token = websocket.cookies.get("taos_session", "")
    if not token:
        return None
    # Same UA-binding check as the API middleware: the terminal is the most
    # sensitive surface, it must not accept a cookie the APIs reject.
    return auth_mgr.validate_session(
        token, user_agent=websocket.headers.get("user-agent", "")
    )


_DEFAULT_PORTS = {"http": "80", "https": "443", "ws": "80", "wss": "443"}


def _authority(value: str, scheme: str = "") -> str:
    """``host[:port]`` lower-cased, with the scheme's default port dropped."""
    value = value.strip().lower().rstrip("/")
    if value.endswith(":" + _DEFAULT_PORTS.get(scheme, "-")):
        value = value[: value.rfind(":")]
    return value


def _desktop_origin_ok(websocket: WebSocket) -> bool:
    """True only when the browser says this socket was opened by the desktop.

    The desktop is served by this controller from the host the browser
    addressed, so its origin is that host: the ``Host`` header, or the public
    host a reverse proxy in front of the controller forwards
    (``X-Forwarded-Host``; a page cannot set request headers on a WebSocket).
    This is the same same-origin rule the console unlock uses
    (``routes.auth._same_origin_or_absent``), except that a missing Origin is
    refused: every browser sends one on a WebSocket handshake. A page served
    from another port of this host is same-site, so the browser still sends
    the session cookie, but its Origin differs and it is refused here.
    """
    origin = websocket.headers.get("origin", "")
    if not origin or "://" not in origin:
        return False
    scheme, _, rest = origin.partition("://")
    got = _authority(rest, scheme.lower())
    if not got:
        return False
    allowed = set()
    host = websocket.headers.get("host", "")
    if host:
        allowed.add(_authority(host, scheme.lower()))
    forwarded = websocket.headers.get("x-forwarded-host", "")
    if forwarded:
        allowed.add(_authority(forwarded.split(",", 1)[0], scheme.lower()))
    return got in allowed


async def _native_agent_owner(websocket: WebSocket, presented: str) -> str | None:
    """Owner user_id when *presented* is the native taOS agent's live registry
    token, else None. Same checks the HTTP middleware applies on the paths
    where it accepts that token (signature, native origin, active status,
    rotation cutoff)."""
    from tinyagentos.agent_token_auth import (
        _enforce_rotation_cutoff,
        _get_keypair,
        _get_store,
        verify_registry_token,
    )
    from tinyagentos.native_agent_identity import NATIVE_AGENT_ORIGIN

    _private_pem, public_pem = _get_keypair(websocket)
    payload = verify_registry_token(presented, public_pem)
    canonical_id = payload.get("sub", "")
    if not canonical_id:
        return None
    record = await _get_store(websocket).get(canonical_id)
    if not record or record.get("origin") != NATIVE_AGENT_ORIGIN or record.get("status") != "active":
        return None
    _enforce_rotation_cutoff(record, payload)
    owner = record.get("user_id")
    return owner or None


async def _terminal_caller(websocket: WebSocket) -> str | None:
    """Who may open a host terminal: the user_id to run it for, or None to refuse.

    The WebSocket scope bypasses ``AuthMiddleware``, so this rebuilds the
    gate HTTP routes get from ``routes.skill_exec._is_admin_or_local_token``:
    an ADMIN session opened from the desktop's own origin, the HOST local
    token (never a per-agent token), or the native taOS agent's registry
    token. A plain member session is refused:
    a terminal is a shell as the controller user. Any lookup error refuses.
    """
    try:
        auth_mgr = websocket.app.state.auth
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            presented = auth_header[7:].strip()
            if presented and auth_mgr.validate_local_token(presented):
                if auth_mgr.get_local_token_agent(presented):
                    return None
                primary = auth_mgr.get_primary_user()
                return primary["id"] if primary else _NO_USER
            if presented:
                try:
                    owner = await _native_agent_owner(websocket, presented)
                except Exception:  # noqa: BLE001 - not a native agent token
                    owner = None
                if owner:
                    return owner
        # The session cookie is the only credential a browser attaches on its
        # own, so it is the only path a foreign page could ride: it must come
        # from the desktop's own origin. The two Bearer paths above need no
        # Origin check because a browser page cannot set an Authorization
        # header on a WebSocket, and neither path reads the cookie.
        if not websocket.cookies.get("taos_session"):
            return None
        if not _desktop_origin_ok(websocket):
            return None
        user_id = _ws_session_user_id(websocket)
        if not user_id:
            return None
        record = auth_mgr.get_user_by_id(user_id)
        if record and record.get("is_admin") is True:
            return user_id
        return None
    except Exception:  # noqa: BLE001 - fail closed
        logger.warning("terminal: caller check failed; refusing", exc_info=True)
        return None


def build_command(config: dict) -> list[str]:
    """Build the PTY command from a connection config dict.

    Supported modes:
      - "local" (default): spawn the user's login shell.
      - "ssh": spawn ssh to a remote host. If a password is supplied we
        shell out via `sshpass` (note: sshpass must be installed on the
        host manually; we deliberately do not auto-install it). Key-based
        auth works with stock ssh and needs no extra packages.
    """
    mode = config.get("mode", "local")
    if mode == "ssh":
        host = str(config.get("host", "")).strip()
        port = int(config.get("port", 22) or 22)
        username = str(config.get("username", "")).strip()
        password = config.get("password", "") or ""

        if not host or not username:
            raise ValueError("SSH requires host and username")

        ssh_args = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-p", str(port),
            f"{username}@{host}",
        ]

        if password:
            # Requires `sshpass` installed on the host (not auto-installed).
            return ["sshpass", "-p", password, *ssh_args]
        return ssh_args

    # Default: local login shell
    shell = os.environ.get("SHELL", "/bin/bash")
    return [shell, "-l"]


@router.websocket("/ws/terminal")
async def terminal_ws(ws: WebSocket):
    # Only an admin session, the host local token or the native taOS agent;
    # refused before accept so nothing is spawned for anyone else.
    user_id = await _terminal_caller(ws)
    if user_id is None:
        await ws.close(code=1008)
        return

    await ws.accept()

    # Wait briefly for the client's first message. It may be either a
    # "connect" config object (local/ssh) or raw terminal input (legacy).
    first: str | None = None
    try:
        first = await asyncio.wait_for(ws.receive_text(), timeout=5.0)
    except asyncio.TimeoutError:
        first = None
    except WebSocketDisconnect:
        return

    config: dict = {}
    initial_input: str | None = None
    if first is not None:
        try:
            parsed = json.loads(first)
            if isinstance(parsed, dict) and parsed.get("type") == "connect":
                config = parsed
            elif isinstance(parsed, dict) and parsed.get("type") == "resize":
                # Legacy clients send resize first — treat as local shell
                # and apply resize after PTY is ready.
                initial_input = first
            else:
                initial_input = first
        except (json.JSONDecodeError, ValueError):
            initial_input = first

    try:
        cmd = build_command(config)
    except ValueError as e:
        await ws.send_text(f"\r\n\x1b[31mError: {e}\x1b[0m\r\n")
        await ws.close()
        return

    # Create PTY pair
    master_fd, slave_fd = pty.openpty()

    # Fork child process
    pid = os.fork()
    if pid == 0:
        # Child: become session leader, attach to slave PTY
        os.close(master_fd)
        os.setsid()
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        if slave_fd > 2:
            os.close(slave_fd)
        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env["COLORTERM"] = "truecolor"
        if user_id:
            env["TAOS_USER_ID"] = user_id  # authenticated user for this PTY session
        try:
            os.execvpe(cmd[0], cmd, env)
        except FileNotFoundError:
            print(f"Command not found: {cmd[0]}", flush=True)
            os._exit(127)
        # Never reaches here

    # Parent: close slave, work with master
    os.close(slave_fd)

    # Non-blocking reads from master
    flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
    fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)

    # If the first message was a resize or raw input (legacy path),
    # process it now that the PTY exists.
    if initial_input is not None:
        handled = False
        try:
            legacy = json.loads(initial_input)
            if isinstance(legacy, dict) and legacy.get("type") == "resize":
                winsize = struct.pack(
                    "HHHH",
                    legacy.get("rows", 24),
                    legacy.get("cols", 80),
                    0,
                    0,
                )
                fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsize)
                handled = True
        except (json.JSONDecodeError, ValueError):
            pass
        if not handled:
            try:
                os.write(master_fd, initial_input.encode("utf-8"))
            except OSError:
                pass

    async def pty_reader():
        try:
            while True:
                await asyncio.sleep(0.02)
                try:
                    data = os.read(master_fd, 65536)
                    if data:
                        await ws.send_text(data.decode("utf-8", errors="replace"))
                except BlockingIOError:
                    pass
                except OSError:
                    break
        except asyncio.CancelledError:
            pass

    task = asyncio.create_task(pty_reader())

    try:
        while True:
            msg = await ws.receive_text()
            # Check for resize command
            try:
                cmd_msg = json.loads(msg)
                if isinstance(cmd_msg, dict) and cmd_msg.get("type") == "resize":
                    winsize = struct.pack(
                        "HHHH",
                        cmd_msg.get("rows", 24),
                        cmd_msg.get("cols", 80),
                        0,
                        0,
                    )
                    fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsize)
                    continue
            except (json.JSONDecodeError, ValueError):
                pass
            os.write(master_fd, msg.encode("utf-8"))
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        try:
            os.kill(pid, signal.SIGTERM)
            os.waitpid(pid, 0)
        except OSError:
            pass
        try:
            os.close(master_fd)
        except OSError:
            pass
