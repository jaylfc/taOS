"""What the service of a place knows about its controller, and how it asks it.

The credential file belongs to the person, so a session can change it. That gains
it no start: orders are signed by the hub, whose key is root's like the address,
and name the place and its owner.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import fcntl
import http.client
import json
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from tinyagentos.coding_start.pinned import parse_fingerprint, pinned_context

CREDENTIAL = Path("~/.config/taos/session-start-credential")
ADDRESS = Path("/etc/taos/session-start/controller")
HUB_KEY = Path("/etc/taos/session-start/hub.pub")
OPENSSL = "/usr/bin/openssl"
# From linux/fcntl.h: not every Python has the names, every kernel with memfd has these.
_ADD_SEALS = 1033
_ALL_SEALS = 0x1 | 0x2 | 0x4 | 0x8  # no more seals, not shorter, not longer, not written
_LIMIT = 4096
_MAX_ANSWER = 128 * 1024
_CREDENTIAL = re.compile(r"taosplc_[A-Za-z0-9_-]{20,128}")
_REF = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}")


class NotUsable(Exception):
    """A file is there and does not say what it should."""


class NoAnswer(Exception):
    """The controller was not reached, or something else answered."""


def _small(path: Path, forbidden: int, owner: int) -> str:
    """FileNotFoundError, or NotUsable; never a hang on what lies in its place."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & forbidden:
                raise NotUsable(f"{path} is not a private file of the right user")
            data = f.read(_LIMIT + 1)
        if len(data) > _LIMIT:
            raise NotUsable(f"{path} is too long")
        return data.decode()
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        raise NotUsable(f"{path} cannot be read") from exc


@dataclass(frozen=True)
class Line:
    """The credential file: who we are to which controller."""

    credential: str
    fingerprint: str
    port: int
    place: str
    owner: str

    @classmethod
    def read(cls, path: Path) -> Line:
        rows = _small(path, 0o077, os.getuid()).splitlines()
        try:
            credential, pin, port, place, owner = rows
            pin = parse_fingerprint(pin)
        except (ValueError, SystemExit):
            raise NotUsable("the credential file looks different") from None
        if not (_CREDENTIAL.fullmatch(credential) and re.fullmatch(r"[0-9]{1,5}", port) and 0 < int(port) < 65536
                and _REF.fullmatch(place) and _REF.fullmatch(owner)):
            raise NotUsable("the credential file looks different")
        return cls(credential, pin, int(port), place, owner)


def read_address(port: int, *, path: Path = ADDRESS, owner: int = 0) -> tuple[str, int]:
    """Host and port, read for each connection: a new address needs no restart. Only
    where to look; who it is the certificate decides."""
    try:
        text = _small(path, 0o022, owner).removesuffix("\n")
        parts = urlsplit(text)
        host, own = parts.hostname or "", parts.port
        host.encode("idna")  # raises on an empty or over-long label
    except (FileNotFoundError, ValueError) as exc:
        raise NotUsable("the address of the controller is missing or not valid") from exc
    if parts.scheme != "https" or not host or text.split() != [text] or not text.isprintable() \
            or "@" in parts.netloc or parts.path not in ("", "/") or "?" in text or "#" in text or own == 0:
        raise NotUsable("the address of the controller is not one https address")
    return host, own or port


def post(line: Line, address: tuple[str, int], path: str, body: dict, timeout: float) -> tuple[int, dict | None]:
    """One request on a connection of its own. No redirect is followed, no proxy asked."""
    connection = http.client.HTTPSConnection(*address, timeout=timeout, context=pinned_context(line.fingerprint))
    try:
        connection.request("POST", path, body=json.dumps(body, ensure_ascii=False).encode(errors="replace"), headers={
            "Authorization": f"Bearer {line.credential}", "Content-Type": "application/json", "Connection": "close"})
        answer = connection.getresponse()
        raw = answer.read(_MAX_ANSWER + 1)
    except (OSError, http.client.HTTPException, ValueError) as exc:  # ValueError: no such host name can exist
        raise NoAnswer(type(exc).__name__) from exc
    finally:
        connection.close()
    try:
        data = json.loads(raw) if raw and len(raw) <= _MAX_ANSWER else None
    except (ValueError, RecursionError):
        data = None
    return answer.status, data if isinstance(data, dict) else None


def _sealed(name: str, data: bytes) -> int:
    """A file no other program of this person can change after we wrote it."""
    fd = os.memfd_create(name, os.MFD_ALLOW_SEALING)
    try:
        os.write(fd, data)
        fcntl.fcntl(fd, _ADD_SEALS, _ALL_SEALS)
    except BaseException:
        os.close(fd)
        raise
    return fd


def signed_by_hub(message: bytes, signature: str, *, key_file: Path = HUB_KEY, owner: int = 0) -> bool:
    """Is this Ed25519 signature the hub's? The key is read each time: root may
    have replaced it."""
    key = _small(key_file, 0o022, owner).strip()
    if not re.fullmatch(r"[0-9a-f]{64}", key) or not re.fullmatch(r"[0-9a-f]{128}", signature):
        return False
    fds: list[int] = []
    try:
        # An Ed25519 public key in its standard wrapper.
        for name, data in (("key", bytes.fromhex("302a300506032b6570032100" + key)), ("message", message),
                           ("signature", bytes.fromhex(signature))):
            fds.append(_sealed(name, data))
        k, m, s = (f"/proc/self/fd/{fd}" for fd in fds)
        return subprocess.run(
            [OPENSSL, "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-rawin", "-inkey", k, "-in", m, "-sigfile", s],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            pass_fds=fds, env={"PATH": "/usr/bin:/bin", "LANG": "C"}).returncode == 0
    finally:
        for fd in fds:
            os.close(fd)
