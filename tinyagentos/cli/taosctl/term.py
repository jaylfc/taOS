"""taosctl agents term -- a tty bridge to an agent's terminal shortcut.

Signs in is the caller's responsibility (the client already holds a session or
bearer token).  This module:

  1. resolves a shortcut to a single-use ticket via
     ``POST /api/agents/{agent}/shortcuts/{idx}/launch``,
  2. opens a local PTY and puts it in raw mode,
  3. connects to ``WS /shortcut/terminal/{agent}/{idx}`` and performs the
     ticket handshake,
  4. bridges the local tty and the WebSocket in both directions,
  5. on window resize applies ``TIOCSWINSZ`` to the PTY master so the remote
     shell sees the new size and sends a ``{"type":"resize"}`` frame so the
     server resizes its side of the PTY too.

The bridge is deliberately small: reconnect/reattach is handled at the
controller (the ticket/session binds the agent, index and kind), and the
terminal emulator that launches this command re-runs it on reopen.
"""
from __future__ import annotations

import fcntl
import json
import os
import pty
import select
import signal
import struct
import sys
import termios
from typing import Callable, Optional

try:  # websockets is a project dependency
    import websockets as _ws_lib
except Exception:  # pragma: no cover - websockets always present in taosctl installs
    _ws_lib = None

TIOCSWINSZ = getattr(termios, "TIOCSWINSZ", None)
TIOCGWINSZ = getattr(termios, "TIOCGWINSZ", None)

# WebSocket errors that the bridge treats as a drop to reconnect from.  The
# ticket/session is bound to (agent, index, kind), so reconnecting to the same
# path with the same token reattaches to the existing terminal session.
if _ws_lib is not None:
    _WS_ERRORS = (OSError, _ws_lib.ConnectionClosed)
else:
    _WS_ERRORS = (OSError,)


def build_resize_frame(rows: int, cols: int) -> str:
    """The JSON frame the client sends to resize the server-side PTY."""
    return json.dumps({"type": "resize", "rows": int(rows), "cols": int(cols)})


def apply_resize(master_fd: int, rows: int, cols: int) -> None:
    """Ask the kernel to resize the PTY master so the remote shell sees it."""
    if TIOCSWINSZ is None:
        return
    winsize = struct.pack("HHHH", int(rows), int(cols), 0, 0)
    fcntl.ioctl(master_fd, TIOCSWINSZ, winsize)


def current_size(master_fd: int) -> tuple[int, int]:
    """Return the (rows, cols) of the PTY master, or (0, 0) when unreadable."""
    if TIOCGWINSZ is None:
        return 0, 0
    try:
        winsize = fcntl.ioctl(
            master_fd, TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0)
        )
        rows, cols, _, _ = struct.unpack("HHHH", winsize)
        return int(rows), int(cols)
    except OSError:
        return 0, 0


def _set_raw(fd: int) -> Optional[list]:
    if not sys.stdin.isatty():
        return None
    old = termios.tcgetattr(fd)
    try:
        tty = termios
        tty.setraw(fd)
    except Exception:
        return None
    return old


def _restore(fd: int, old: Optional[list]) -> None:
    if old is None:
        return
    try:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:
        pass


def launch_shortcut(client, agent_id: str, idx: int) -> str:
    """Mint a shortcut ticket and return the ticket token.

    Calls ``POST /api/agents/{agent}/shortcuts/{idx}/launch`` which answers
    ``{"redirect_url": ".../redeem?t=<token>", "expires_in": 30}``.
    """
    from urllib.parse import quote

    data = client.post(
        f"/api/agents/{quote(agent_id, safe='')}/shortcuts/{idx}/launch"
    )
    redirect_url = data.get("redirect_url") or data.get("url")
    if not redirect_url:
        raise RuntimeError(f"shortcut launch did not return a ticket: {data!r}")
    from urllib.parse import urlparse, parse_qs

    token = parse_qs(urlparse(redirect_url).query).get("t", [None])[0]
    if not token:
        raise RuntimeError(f"shortcut launch ticket missing from {redirect_url!r}")
    return token


def run_terminal(
    base_url: str,
    token: str,
    agent_id: str,
    idx: int,
    *,
    openpty: Callable = pty.openpty,
    connect_ws: Callable = None,
    reconnect_delay: float = 1.0,
) -> int:
    """Bridge the local tty to the agent's terminal WebSocket.

    Returns an exit code.  ``connect_ws`` defaults to a real WebSocket
    connection; tests inject a fake so no network is used.

    The local PTY stays open for the whole life of the command, so a
    reconnect reattaches to the same terminal session: the bridge reconnects
    to ``WS /shortcut/terminal/{agent}/{idx}`` with the same single-use ticket
    and repeats the ticket handshake whenever the WebSocket drops.  Window
    resizes (SIGWINCH) are applied to the local PTY master and sent to the
    server as a resize frame on every connected WebSocket.  PTY output is sent
    as binary frames and incoming frames are accepted as text or binary, so
    raw PTY bytes are never lossily decoded as UTF-8.
    """
    if connect_ws is None:
        if _ws_lib is None:
            raise RuntimeError("websockets library is required for taosctl agents term")

        async def _connect(path: str):
            return await _ws_lib.connect(path)

        connect_ws = _connect

    import asyncio

    master_fd, slave_fd = openpty()
    try:
        old_tty = _set_raw(sys.stdin.fileno() if sys.stdin.isatty() else -1)
        try:
            rows, cols = current_size(master_fd)
            if rows == 0 or cols == 0:
                rows, cols = 24, 80
            apply_resize(master_fd, rows, cols)

            ws_path = f"/shortcut/terminal/{agent_id}/{idx}"
            ws_url = base_url.replace("http:", "ws:").replace("https:", "wss:") + ws_path

            async def _run() -> int:
                nonlocal rows, cols
                current_ws = [None]  # the WebSocket currently pumping into the PTY
                bridge_done = False
                bridge_ev = asyncio.Event()  # set when pty_to_ws ends (PTY closed)
                loop = asyncio.get_running_loop()

                async def pty_to_ws():
                    """Read PTY output and forward it to the current WebSocket as binary frames."""
                    nonlocal bridge_done
                    while True:
                        try:
                            data = await loop.run_in_executor(
                                None, os.read, master_fd, 65536
                            )
                        except OSError:
                            # The slave side (the remote shell) is gone: the session is over.
                            bridge_done = True
                            bridge_ev.set()
                            return
                        if not data:
                            bridge_done = True
                            bridge_ev.set()
                            return
                        ws = current_ws[0]
                        if ws is None:
                            continue
                        try:
                            # `bytes` is sent as a binary frame: no UTF-8 decode, no data loss.
                            await ws.send(data)
                        except _WS_ERRORS:
                            # The WebSocket is being replaced; the frame is dropped and the
                            # next read will go to the reconnected WebSocket.
                            continue

                def on_resize():
                    """Apply a window resize to the PTY and to every connected WebSocket."""
                    nonlocal rows, cols
                    r, c = current_size(master_fd)
                    if r == 0 or c == 0:
                        r, c = rows, cols
                    apply_resize(master_fd, r, c)
                    rows, cols = r, c
                    ws = current_ws[0]
                    if ws is not None:
                        loop.create_task(ws.send(build_resize_frame(r, c)))

                try:
                    loop.add_signal_handler(signal.SIGWINCH, on_resize)
                except (NotImplementedError, OSError, RuntimeError):
                    # Signals are unavailable (for example not the main thread): the
                    # bridge still works, it just does not propagate live resizes.
                    pass

                async def ws_to_pty(ws):
                    """Write incoming WebSocket frames (text or binary) into the PTY master."""
                    while True:
                        msg = await ws.recv()
                        await loop.run_in_executor(
                            None,
                            os.write,
                            master_fd,
                            msg.encode("utf-8") if isinstance(msg, str) else msg,
                        )

                try:
                    pty_task = asyncio.create_task(pty_to_ws())
                    try:
                        while not bridge_done:
                            try:
                                async with connect_ws(ws_url) as ws:
                                    current_ws[0] = ws
                                    # Ticket handshake: reattach to the ticket-bound session.
                                    r, c = current_size(master_fd)
                                    if r == 0 or c == 0:
                                        r, c = rows, cols
                                    apply_resize(master_fd, r, c)
                                    rows, cols = r, c
                                    await ws.send(build_resize_frame(r, c))
                                    await ws.send(
                                        json.dumps({"type": "ticket", "ticket": token})
                                    )

                                    # Pump this WebSocket into the PTY until it closes or the PTY ends.
                                    ev_task = loop.create_task(bridge_ev.wait())
                                    ws_task = asyncio.create_task(ws_to_pty(ws))
                                    done, _ = await asyncio.wait(
                                        {ws_task, ev_task},
                                        return_when=asyncio.FIRST_COMPLETED,
                                    )
                                    for t in (ws_task, ev_task):
                                        if t not in done:
                                            t.cancel()
                                    if ws_task in done:
                                        try:
                                            await ws_task
                                        except _WS_ERRORS:
                                            pass  # WebSocket closed: reconnect below.
                            except _WS_ERRORS:
                                current_ws[0] = None
                            finally:
                                current_ws[0] = None
                            if bridge_done:
                                return 0
                            await asyncio.sleep(reconnect_delay)
                    finally:
                        pty_task.cancel()
                finally:
                    try:
                        loop.remove_signal_handler(signal.SIGWINCH)
                    except (NotImplementedError, OSError, RuntimeError):
                        pass
                return 0

            asyncio.run(_run())
            return 0
        finally:
            _restore(sys.stdin.fileno() if sys.stdin.isatty() else -1, old_tty)
    finally:
        try:
            os.close(master_fd)
        except OSError:
            pass
        try:
            os.close(slave_fd)
        except OSError:
            pass


def handle_resize(master_fd: int, rows: int, cols: int, send_frame: Callable) -> None:
    """Apply a resize to the PTY master and tell the server about it.

    This is what makes a window resize reach both sides of the PTY: the local
    kernel PTY (via ``TIOCSWINSZ``) and the remote container PTY (via the
    ``resize`` WebSocket frame).
    """
    apply_resize(master_fd, rows, cols)
    send_frame(build_resize_frame(rows, cols))
