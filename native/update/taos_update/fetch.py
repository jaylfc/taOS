# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plain release downloads (never the rate-limited API), with a size cap, a hash and a pace."""
import hashlib
import urllib.error
import urllib.request
from pathlib import Path

from .config import UpdateError

AGENT = {"User-Agent": "taos-desktop-update"}


class Offline(UpdateError):
    pass


class Missing(UpdateError):
    pass


def _open(url: str):
    try:
        reply = urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise Missing("That file is not published.") from exc
        raise Offline("The update server did not answer properly. Try again later.") from exc
    except urllib.error.URLError as exc:
        # over file:// (the tests' server) a missing FILE in a reachable folder is "not published"
        if url.startswith("file:") and Path(url[7:]).parent.is_dir():
            raise Missing("That file is not published.") from exc
        raise Offline("The update server cannot be reached. Check the network.") from exc
    except OSError as exc:
        raise Offline("The update server cannot be reached. Check the network.") from exc
    if url.startswith("https:") and not reply.geturl().startswith("https:"):
        raise Offline("The update server sent the download somewhere unsafe.")
    return reply


def small(url: str, limit: int = 1 << 20) -> bytes:
    try:
        with _open(url) as reply:
            data = reply.read(limit + 1)
    except OSError as exc:
        raise Offline("The download stopped. Try again.") from exc
    if len(data) > limit:
        raise UpdateError("The update server sent far more than expected.")
    return data


def large(url: str, dest: Path, sha256: str, pace, limit: int = 1 << 30) -> None:
    """Download to `dest` (in a root-only folder) and keep it only when the bytes hash to `sha256`."""
    digest, size = hashlib.sha256(), 0
    try:
        with _open(url) as reply, open(dest, "xb") as out:
            while block := reply.read(1 << 20):
                size += len(block)
                if size > limit:
                    raise UpdateError("The download is far larger than expected.")
                pace(len(block))
                digest.update(block)
                out.write(block)
    except OSError as exc:
        dest.unlink(missing_ok=True)
        raise Offline("The download stopped. Try again.") from exc
    if digest.hexdigest() != sha256:
        dest.unlink()
        raise UpdateError("The download does not match its checksum, so it was thrown away.")
