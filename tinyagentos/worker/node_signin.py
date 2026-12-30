"""Node sign-in service: pair once, then signed in everywhere (tsk-4j6xcg).

Runs on a paired worker node (taosdesktop, the phone) beside the worker agent,
with the same controller url, worker name and state dir. It serves the local
sign-in socket the native apps already speak (``taos-session sso``), so with no
local controller a person logged in on this machine is signed in to the hub
(the Pi) with no username or password.

Who is asking comes from the kernel (SO_PEERCRED); the request carries no
name. Only a person's account is forwarded: 1000 <= uid < 60000 with a real
login shell. The hub decides which taOS person that uid is (a link made by the
owner's one approval) and whether that person turned on sign-in from this
machine; this service only signs the request with the node's pairing key.

Protocol (unchanged from the controller's desktop socket, plus ``base_url``):
  {"op": "session", "kind": "desktop"} -> {"session", "user_agent", "expires_in", "username", "base_url"}
  {"op": "release", "kind": "desktop"} -> {"ok": true}  (ends this uid's session of that kind on the hub)
  {"op": "saver"} -> {"key", "expires_in", "path", "user_id", "base_url"}  (the screensaver's own
            read-only key; never a session)
  errors -> {"error": "<code>"}: unlinked, unpaired, pending_approval, approval_denied,
            approver_mismatch, not_opted_in, switched_off, remote_unavailable, bad_request,
            insecure_link (only saver: the hub is reached over plain http outside the tailnet)

Run: ``python -m tinyagentos.worker.node_signin <controller-url> --name <worker> --state-dir <dir>``
(systemd/taos-node-signin.service).
"""
from __future__ import annotations

import argparse
import asyncio
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import socket
from pathlib import Path
from typing import Callable

import httpx

from tinyagentos.atomic_io import atomic_write_bytes
from tinyagentos.desktop_sso import DEFAULT_SOCKET, peer_uid
from tinyagentos.device_link_policy import link_is_private
from tinyagentos.worker.pairing import default_state_dir, load_signing_key, sign_request_headers

logger = logging.getLogger(__name__)

ISSUE_PATH = "/api/cluster/sso/node-issue"
RELEASE_PATH = "/api/cluster/sso/node-release"
SAVER_PATH = "/api/cluster/sso/node-saver"
UID_MIN, UID_MAX = 1000, 60000
_NO_LOGIN = ("nologin", "false")
_KIND = re.compile(r"^[a-z0-9-]{1,16}$")
_MAX_REQUEST = 4096
#: Hub refusals passed through to the client as they are.
_PASS_THROUGH = {"pending_approval", "approval_denied", "approver_mismatch", "not_opted_in", "unlinked"}
_SAVER_ADDRESS = "/api/saver/v1/activity"
#: Holds the sha256 of a key the hub no longer knows, never the key.
REFUSED_MARKER = "refused_key.sha256"
REFUSAL_CODES = {"worker_not_paired", "bad_signature"}


def login_account(uid: int) -> str | None:
    """The account name of *uid* when it is a person's login, else None."""
    import pwd

    try:
        pw = pwd.getpwuid(uid)
    except KeyError:
        return None
    shell = (pw.pw_shell or "").strip()
    if not shell or os.path.basename(shell) in _NO_LOGIN:
        return None
    return pw.pw_name


class NodeSigninService:
    def __init__(
        self,
        controller_url: str,
        name: str,
        state_dir: Path,
        socket_path: str | Path = DEFAULT_SOCKET,
        *,
        peer_uid_fn: Callable[[socket.socket], int] = peer_uid,
        account_fn: Callable[[int], str | None] = login_account,
        http_client: httpx.AsyncClient | None = None,
    ):
        self.controller_url = controller_url.rstrip("/")
        self.name = name
        self.state_dir = Path(state_dir)
        self.socket_path = Path(socket_path)
        self._peer_uid = peer_uid_fn
        self._account = account_fn
        self._http = http_client
        self._server: asyncio.AbstractServer | None = None
        self._refused_unsaved: str | None = None  # only when the mark could not be written

    # ---- socket lifecycle -------------------------------------------------
    async def start(self) -> None:
        sp = self.socket_path
        if sp.is_socket():
            if _socket_is_live(sp):
                # A local controller (or another copy) is serving it: never steal it.
                raise RuntimeError(f"{sp} is served by another process")
            sp.unlink()
        elif sp.exists():
            raise RuntimeError(f"{sp} exists and is not a socket")
        self._server = await asyncio.start_unix_server(self._handle, path=str(sp))
        # Any local account may connect; what it gets is decided by its kernel uid.
        os.chmod(sp, 0o666)

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
            try:
                self.socket_path.unlink()
            except OSError:
                pass

    # ---- hub calls ----------------------------------------------------------
    def _remember_refused_key(self, key: bytes) -> None:
        digest = hashlib.sha256(key).hexdigest()
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(self.state_dir / REFUSED_MARKER, (digest + "\n").encode(), mode=0o600)
        except OSError:
            self._refused_unsaved = digest
            logger.debug("node sign-in: could not write the mark of the refused key")

    def _is_refused_key(self, key: bytes) -> bool:
        """The mark is read each time: ``--pair-only`` takes it away when the
        hub accepts the key after all, while this service goes on running."""
        digest = hashlib.sha256(key).hexdigest()
        if self._refused_unsaved == digest:
            return True
        try:
            return (self.state_dir / REFUSED_MARKER).read_text().strip() == digest
        except (OSError, ValueError):
            return False

    async def _post(self, path: str, payload: dict) -> tuple[int, dict]:
        key = load_signing_key(self.state_dir)
        if key is None:
            return 401, {"error": "unpaired"}
        if self._is_refused_key(key):
            return 401, {"error": "unpaired"}
        body = json.dumps({**payload, "nonce": secrets.token_hex(16)}).encode()
        headers = sign_request_headers(key, self.name, "POST", path, body)
        headers["Content-Type"] = "application/json"
        client = self._http or httpx.AsyncClient(timeout=10.0)
        try:
            resp = await client.post(self.controller_url + path, content=body, headers=headers)
        finally:
            if self._http is None:
                await client.aclose()
        try:
            out = resp.json()
        except ValueError:
            out = {}
        if not isinstance(out, dict):
            out = {}
        code = out.get("code") or out.get("error")
        if resp.status_code == 401 and code in REFUSAL_CODES:
            self._remember_refused_key(key)
        return resp.status_code, out

    async def _reply_for(self, uid: int, req: dict) -> dict:
        op = req.get("op")
        kind = str(req.get("kind") or "desktop")
        if op == "saver":
            kind = "saver"
        if op not in ("session", "release", "saver") or not _KIND.match(kind):
            return {"error": "bad_request"}
        account = self._account(uid) if UID_MIN <= uid < UID_MAX else None
        if account is None:
            return {"error": "unlinked"}  # root, system, nobody, container uids: never forwarded
        payload = {"local_uid": uid, "kind": kind}
        try:
            if op == "release":
                status, out = await self._post(RELEASE_PATH, payload)
                if status == 200:
                    return {"ok": True}
                return self._refusal(status, out)
            if op == "saver":
                # A key that is asked for all day must not cross a network in the clear.
                if not link_is_private(self.controller_url):
                    return {"error": "insecure_link"}
                status, out = await self._post(SAVER_PATH, payload)
            else:
                status, out = await self._post(ISSUE_PATH, {**payload, "local_user": account})
        except httpx.HTTPError:
            logger.warning("node sign-in: hub unreachable")
            return {"error": "remote_unavailable"}
        if op == "saver":
            return self._saver_reply(status, out)
        if status == 200 and out.get("session"):
            return {
                "session": out["session"],
                "user_agent": out.get("user_agent", ""),
                "expires_in": out.get("expires_in", 0),
                "username": out.get("username", ""),
                # The session belongs to the hub, not to anything on this machine.
                "base_url": self.controller_url,
            }
        return self._refusal(status, out)

    def _saver_reply(self, status: int, out: dict) -> dict:
        key, person = out.get("key"), out.get("user_id")
        # The one address a key is for is fixed: a hub cannot send the program elsewhere.
        if status == 200 and isinstance(key, str) and key and isinstance(person, str) and person \
                and out.get("path") == _SAVER_ADDRESS:
            return {"key": key, "expires_in": out.get("expires_in", 0), "path": _SAVER_ADDRESS,
                    "user_id": person, "base_url": self.controller_url}
        code = out.get("error")
        # A hub without the route does not exempt the path, so it says this and
        # not 404. The pairing is fine: a refused pairing names another error.
        if status == 401 and code == "Authentication required":
            return {"error": "remote_unavailable"}
        if code == "switched_off":
            return {"error": code}
        return self._refusal(status, out)

    def _refusal(self, status: int, out: dict) -> dict:
        if status == 401:
            code = out.get("code") or out.get("error")
            if code in REFUSAL_CODES or code == "unpaired":
                return {"error": "unpaired"}
            return {"error": "remote_unavailable"}
        code = out.get("code") or out.get("error")
        return {"error": code if code in _PASS_THROUGH else "remote_unavailable"}

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            uid = self._peer_uid(writer.get_extra_info("socket"))
            try:
                line = await asyncio.wait_for(reader.readline(), 5)
                req = json.loads(line[:_MAX_REQUEST] or b"{}")
                if not isinstance(req, dict):
                    raise ValueError
                out = await self._reply_for(uid, req)
            except (ValueError, asyncio.TimeoutError):
                out = {"error": "bad_request"}
            writer.write(json.dumps(out).encode() + b"\n")
            await writer.drain()
        except Exception:
            logger.exception("node sign-in: request failed")
        finally:
            writer.close()


def _socket_is_live(path: Path) -> bool:
    """True when something accepts connections on *path* (probe, never unlink first)."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        s.connect(str(path))
        return True
    except OSError as exc:
        return exc.errno not in (errno.ECONNREFUSED, errno.ENOENT)
    finally:
        s.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="taOS node sign-in service")
    ap.add_argument("controller", help="hub (controller) URL")
    ap.add_argument("--name", default=socket.gethostname(), help="this worker's paired name")
    ap.add_argument("--state-dir", type=Path, default=None, help="worker state dir (holds the pairing key)")
    ap.add_argument("--socket", default=os.environ.get("TAOS_DESKTOP_SSO_SOCKET", DEFAULT_SOCKET))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    svc = NodeSigninService(args.controller, args.name, args.state_dir or default_state_dir(), args.socket)

    async def _run() -> None:
        await svc.start()
        try:
            await asyncio.Event().wait()
        finally:
            await svc.stop()

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
