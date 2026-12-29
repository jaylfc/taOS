"""Which machine a row is about: its fixed id and its present name (tsk-cpy76b).

Every route that names a machine adds three fields from here, beside whatever
it already sends: ``device_id``, ``device_name`` and ``is_controller``. The id
decides which machine is meant; the name is only shown. ``"local"`` stays the
routing key for the controller and is never a name to show.

Ids:

* controller: the ``dl-`` id of its device-link key, made on first use and
  written to ``<data>/controller-id``, which a backup carries (never the key).
  A copy of the data folder on a second machine is the same controller to
  every reader; delete ``controller-id`` and ``device_link_key.pem`` there to
  make it a new one.
* worker: the node sign-in id, ``worker:<name>:<key fingerprint>``. A computer
  paired again is a new computer. No live pairing key means no id: unknown is
  never invented.
"""
from __future__ import annotations

import functools
import hashlib
import logging
import os
import re
import socket
from pathlib import Path
from urllib.parse import urlsplit

from tinyagentos.model_activity import CONTROLLER_WORKER

logger = logging.getLogger(__name__)

ID_FILE = "controller-id"
_ID = re.compile(r"^dl-[0-9a-f]{16}$")
#: What the code and its records call the controller in place of a name.
CONTROLLER_ALIASES = frozenset({"", "local", "controller", "host"})
_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
_UNKNOWN = {"device_id": None, "device_name": None, "is_controller": None}


def node_did_for(name: str, key: bytes) -> str:
    return f"worker:{name}:{hashlib.sha256(key).hexdigest()[:16]}"


def controller_device_id(data_dir) -> str | None:
    """This controller's id, the same on every start. None when it cannot be kept."""
    path = Path(data_dir) / ID_FILE
    try:
        kept = path.read_text(encoding="ascii").strip()
        if _ID.match(kept):
            return kept
    except (OSError, UnicodeError):
        pass
    try:
        from tinyagentos.device_link import load_or_create_keypair

        made = load_or_create_keypair(Path(data_dir) / "device_link_key.pem")[2]
        from tinyagentos.atomic_io import atomic_write_text

        atomic_write_text(path, made + os.linesep, mode=0o644)
        return made
    except Exception:  # a row without an id is fine, a failed GET is not
        logger.warning("cluster identity: no controller id could be kept", exc_info=True)
        return None


def controller_name(config) -> str:
    """``server.name`` when the person set one, else the short host name."""
    server = getattr(config, "server", None)
    given = str(server.get("name") or "").strip() if isinstance(server, dict) else ""
    return given or socket.gethostname().split(".")[0].strip()


def controller_identity(state) -> dict:
    return {
        "device_id": controller_device_id(state.data_dir),
        "device_name": controller_name(getattr(state, "config", None)),
        "is_controller": True,
    }


async def _pairing_key(state, name: str) -> bytes | None:
    pairing = getattr(state, "cluster_pairing", None)
    if pairing is None or getattr(pairing, "_db", None) is None:
        return None
    return await pairing.get_signing_key(name)


async def worker_identity(state, name: str) -> dict:
    """The paired computer called *name*."""
    key = await _pairing_key(state, name)
    return {"device_id": node_did_for(name, key) if key else None,
            "device_name": name, "is_controller": False}


def _never_fails(lookup):
    """A machine that cannot be told is unknown; the route or stream goes on."""
    @functools.wraps(lookup)
    async def wrapped(state, subject):
        try:
            return await lookup(state, subject)
        except Exception:
            logger.warning("cluster identity: a machine could not be told", exc_info=True)
            return dict(_UNKNOWN)
    return wrapped


@_never_fails
async def target_identity(state, name: str | None) -> dict:
    """A placement as records write it: ``"local"``, empty or a worker's name.
    The other words for the controller mean it only while no worker is called so."""
    if not name or name == "local":
        return controller_identity(state)
    if name in CONTROLLER_ALIASES:
        cluster = getattr(state, "cluster_manager", None)
        registered = cluster is not None and cluster.get_worker(name) is not None
        if not registered and not await _pairing_key(state, name):
            return controller_identity(state)
    return await worker_identity(state, str(name))


@_never_fails
async def row_identity(state, worker) -> dict:
    """A cluster registry row. The row called ``local`` is the controller's own
    unless a paired computer registered it with its pairing key."""
    if worker.name == "local":
        key = await _pairing_key(state, "local")
        if not key or getattr(worker, "signing_key", b"") != key:
            return controller_identity(state)
    return await worker_identity(state, worker.name)


@_never_fails
async def name_identity(state, name: str | None) -> dict:
    """The machine a registry row name or a placement means."""
    cluster = getattr(state, "cluster_manager", None)
    row = cluster.get_worker(name) if cluster is not None and name else None
    if row is not None:
        return await row_identity(state, row)
    return await target_identity(state, name)


async def url_identity(state, url: str) -> dict:
    """A backend the controller is configured with: only loopback says which
    machine it is. Anything else is unknown, not guessed."""
    try:
        host = urlsplit(url or "").hostname or ""
    except ValueError:
        host = ""
    return controller_identity(state) if host in _LOOPBACK else dict(_UNKNOWN)


@_never_fails
async def event_identity(state, name: str | None) -> dict:
    """The machine a model event names. The feed writes ``"controller"`` for the
    controller's own events, whatever a paired worker is called."""
    if name == CONTROLLER_WORKER:
        return controller_identity(state)
    return await name_identity(state, name)


async def with_identity(state, rows: list, key: str, lookup=None) -> list:
    """Copies of *rows*, each with the identity of the machine ``row[key]`` names."""
    seen: dict = {}
    out = []
    for row in rows:
        name = row.get(key)
        if name not in seen:
            seen[name] = await (lookup or name_identity)(state, name)
        out.append({**row, **seen[name]})
    return out
