"""The in-test apphost that tests/test_tuiui_conduit.py talks to."""

from __future__ import annotations

import json
import os
import socket
import threading


class StubApphost:
    """In-test apphost: newline-delimited externally-tagged JSON over AF_UNIX.

    The state model mirrors the real apphost: an ``AppId`` counter starts at
    1 and increments per spawn; ``Roster`` includes the stored meta blob;
    ``SetMeta`` updates the meta blob for an existing app.
    """

    def __init__(self, socket_path: str) -> None:
        self.socket_path = socket_path
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(socket_path)
        # The real apphost publishes a mode-0600 socket inside a mode-0700
        # per-user directory; bind() alone leaves it at 0777 & ~umask, which
        # the client's ownership guard rightly refuses.
        os.chmod(socket_path, 0o600)
        self._listener.listen(1)
        self._listener.settimeout(2.0)
        self._stop = threading.Event()
        self._next_app = 1
        self._apps: dict[int, dict] = {}
        self._client: socket.socket | None = None
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self._client = conn
            conn.settimeout(2.0)
            buf = b""
            try:
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(65536)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if not line:
                            continue
                        msg = json.loads(line.decode("utf-8"))
                        self._handle(conn, msg)
            except (ConnectionResetError, BrokenPipeError, json.JSONDecodeError, OSError):
                return
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _send(self, conn: socket.socket, payload: dict) -> None:
        line = (json.dumps(payload) + "\n").encode("utf-8")
        try:
            conn.sendall(line)
        except OSError:
            pass

    def _frame(
        self,
        app: int,
        rows: int = 3,
        cols: int = 6,
        text: str = "",
        flags: int = 0,
    ) -> dict:
        chars = list(text.ljust(rows * cols, " "))
        row_cells = [
            [c for c in chars[i * cols:(i + 1) * cols]]
            for i in range(rows)
        ]
        return {
            "Frame": {
                "grid": {
                    "cols": cols,
                    "rows_list": [
                        {"cols": [{"ch": ch} for ch in row]}
                        for row in row_cells
                    ],
                },
                "cursor": [0, 0],
                "flags": flags,
                "images": [],
                "image_data": [],
                "clear": False,
                "switch_to": None,
                "clipboard": None,
            }
        }

    def _handle(self, conn: socket.socket, msg: dict) -> None:
        if "Spawn" in msg:
            spawn = msg["Spawn"]
            app_id = self._next_app
            self._next_app += 1
            self._apps[app_id] = {
                "cmd": spawn.get("cmd", ""),
                "args": list(spawn.get("args", [])),
                "pid": 10000 + app_id,
                "cols": int(spawn.get("cols", 80)),
                "rows": int(spawn.get("rows", 24)),
                "age_secs": 0,
                "alive": True,
                "meta": None,
            }
            self._send(conn, {"Spawned": {"app": app_id, "pid": self._apps[app_id]["pid"]}})
            self._send(conn, self._frame(app_id, rows=2, cols=6, text="hi"))
            return
        if "Input" in msg:
            return
        if "ListApps" in msg:
            roster = [
                {
                    "app": app_id,
                    "cmd": info["cmd"],
                    "args": info["args"],
                    "pid": info["pid"],
                    "cols": info["cols"],
                    "rows": info["rows"],
                    "age_secs": info["age_secs"],
                    "alive": info["alive"],
                    "meta": info["meta"],
                }
                for app_id, info in self._apps.items()
            ]
            self._send(conn, {"Roster": roster})
            return
        if "SetMeta" in msg:
            sm = msg["SetMeta"]
            if sm["app"] in self._apps:
                self._apps[sm["app"]]["meta"] = sm["meta"]
            return
        if "Kill" in msg:
            if msg["Kill"]["app"] in self._apps:
                self._apps[msg["Kill"]["app"]]["alive"] = False
            return
        if "Shutdown" in msg:
            self._stop.set()
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return

    def stop(self) -> None:
        self._stop.set()
        try:
            self._listener.close()
        except OSError:
            pass
        if self._client is not None:
            try:
                self._client.close()
            except OSError:
                pass
        self._thread.join(timeout=2.0)
        try:
            os.unlink(self.socket_path)
        except OSError:
            pass
