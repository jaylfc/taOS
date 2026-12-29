"""Sockets tied to the agents' card, and the servers that run on them."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import socket

import uvicorn

logger = logging.getLogger(__name__)

# The same bound __main__ puts on its own listeners.
GRACEFUL_SHUTDOWN_SECS = 5


class TieError(RuntimeError):
    """The card cannot be tied; nothing is listening."""


def open_tied_socket(card: str, address: str, port: int) -> socket.socket:
    """A listening socket that only hears ``card``, on the card's address.

    Order: create, SO_BINDTODEVICE, bind, listen. On any failure the socket is
    closed and ``TieError`` carries the reason. There is no other address to
    fall back to, and never the wildcard.
    """
    if address in ("", "0.0.0.0"):
        raise TieError(f"{card}: refusing to listen on every address")
    option = getattr(socket, "SO_BINDTODEVICE", None)
    if option is None:
        raise TieError("this system cannot tie a socket to a card (no SO_BINDTODEVICE)")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, option, card.encode() + b"\0")
        sock.bind((address, port))
        sock.listen(128)
        sock.setblocking(False)
    except OSError as exc:
        sock.close()
        raise TieError(f"cannot tie {address}:{port} to {card}: {exc.strerror or exc}") from exc
    return sock


class _LinkServer(uvicorn.Server):
    """``__main__`` owns SIGTERM; these servers are started and stopped at any
    time, so they must never capture or restore a signal handler."""

    @contextlib.contextmanager
    def capture_signals(self):
        yield


class CardSockets:
    """One tied socket per port on one card, each with its own uvicorn server."""

    def __init__(self, card: str, address: str, index: int, apps: dict):
        self.address, self.index = address, index
        self.sockets: list[socket.socket] = []
        try:
            for port in apps:
                if port:
                    self.sockets.append(open_tied_socket(card, address, port))
        except TieError:
            for sock in self.sockets:
                sock.close()
            raise
        self._servers: list[tuple[uvicorn.Server, asyncio.Task]] = []
        for sock, app in zip(self.sockets, [a for p, a in apps.items() if p]):
            server = _LinkServer(uvicorn.Config(
                app, lifespan="off", log_config=None,
                # The sender check needs the real peer: no forwarded headers.
                proxy_headers=False,
                backlog=128,
                timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECS,
            ))
            self._servers.append((server, asyncio.create_task(self._serve(server, sock))))

    @property
    def key(self) -> tuple[str, int]:
        return (self.address, self.index)

    async def _serve(self, server: uvicorn.Server, sock: socket.socket) -> None:
        try:
            await server.serve(sockets=[sock])
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - never fatal to the controller
            logger.error("agent link: listener stopped: %s", type(exc).__name__)
        finally:
            sock.close()

    async def close(self) -> None:
        for server, _ in self._servers:
            server.should_exit = True
        tasks = [task for _, task in self._servers]
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=GRACEFUL_SHUTDOWN_SECS + 3)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.wait(pending, timeout=1)
        for sock in self.sockets:
            sock.close()
