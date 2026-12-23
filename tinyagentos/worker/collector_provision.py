"""Keeps the coding sessions collectors of this worker's containers supplied.

Which containers is the controller's record, and the writing is done by a
root-owned helper (``scripts/taos-collector-helper.py``) that believes only
what the controller signed. This loop carries messages between the two. It
runs for as long as the worker does, so a restart, a lost or restored file and
a re-made controller record are all picked up by the next round.

What the worker trusts here is the root-owned key the helper reads, not its own
pin, and it needs no package beyond httpx: the helper checks the signature on
the list before anything is sent to the credential route.
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import logging
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.session_collector.pinning import pinned_context
from tinyagentos.worker.link_pin import load_pin
from tinyagentos.worker.pairing import load_signing_key, sign_request_headers

logger = logging.getLogger(__name__)

HELPER = "/usr/local/libexec/taos-collector-helper"
SUDO = "/usr/bin/sudo"
HUB_KEY_FILE = Path("/etc/taos/collector/hub.pub")  # written by the root step
STATUS_FILENAME = "collector-status.json"
LIST_PATH = "/api/cluster/coding-collector/containers"
GET_PATH = "/api/cluster/coding-collector/credential"
INTERVAL_S = 60
MAX_WAIT_S = 15 * 60  # after repeated failed writes
_HELPER_TIMEOUT_S = 180
_monotonic = time.monotonic


class HelperError(Exception):
    pass


async def run_helper(action: str, payload: dict) -> dict:
    """Run the installed helper. What it is given goes on stdin only."""
    process = await asyncio.create_subprocess_exec(
        SUDO, "-n", HELPER, action, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(
            process.communicate(json.dumps(payload).encode()), _HELPER_TIMEOUT_S)
    except TimeoutError:
        raise HelperError(f"{action}: no answer from the helper") from None
    finally:
        # No kill: the helper runs as root under sudo and this user may not
        # signal it. Every step of it is bounded, so it ends by itself and the
        # event loop reaps it. It must still see the end of its input, which
        # communicate() leaves open when cancelled while still sending.
        process.stdin.close()
    if process.returncode != 0:
        raise HelperError(f"{action}: {err.decode(errors='replace').strip()[-200:]}")
    return json.loads(out)


def _ours(answer: dict, name: str, nonce: str) -> dict:
    """The list in ``answer``, if it is the answer to this ask. That the
    controller signed it is checked by the helper (``state``), before anything
    in it is used to send."""
    listed = json.loads(answer["body"])
    if listed["worker"] != name or listed["nonce"] != nonce or listed["expires"] <= time.time():
        raise ValueError("the list is not the answer to this request")
    return listed


async def _post(client: httpx.AsyncClient, url: str, path: str, key: bytes, name: str,
                body: dict) -> dict:
    raw = json.dumps(body).encode()
    reply = await client.post(url + path, content=raw, headers={
        **sign_request_headers(key, name, "POST", path, raw),
        "Content-Type": "application/json"})
    reply.raise_for_status()
    return reply.json()


async def provision_once(controller_url: str, name: str, key: bytes, *, helper=run_helper,
                         transport=None, problems: dict | None = None,
                         backoff: dict | None = None) -> int:
    """One round; returns how many credential files were written.

    ``problems`` is filled with why a container was not supplied. ``backoff``
    is kept between rounds: a failed write leaves a credential made for
    nothing, so it is not tried again every minute.
    """
    problems = {} if problems is None else problems
    backoff = {} if backoff is None else backoff
    nonce = secrets.token_hex(16)
    async with httpx.AsyncClient(timeout=15, transport=transport) as plain:
        answer = await _post(
            plain, controller_url.rstrip("/"), LIST_PATH, key, name, {"nonce": nonce})
    listed = _ours(answer, name, nonce)
    if not listed["containers"]:
        return 0
    host = urlsplit(controller_url).hostname or ""
    host = f"[{host}]" if ":" in host else host
    secure = f"https://{host}:{int(listed['tls_port'])}"
    try:
        context = pinned_context(listed["server_cert_fingerprint"])
    except SystemExit as exc:  # the collector's own way to stop, not the worker's
        raise ValueError(str(exc)) from None
    signed = {"body": answer["body"], "signature": answer["signature"]}
    written = 0
    async with httpx.AsyncClient(timeout=15, verify=context, transport=transport) as client:
        for entry in listed["containers"]:
            label = str(entry.get("name"))
            waiting = backoff.get(entry["id"])
            if waiting and _monotonic() < waiting["until"]:
                problems[label] = waiting["why"]
                continue
            writing = False
            try:
                found = await helper("state", {"answer": signed, "id": entry["id"]})
                reply = await _post(client, secure, GET_PATH, key, name, {
                    "nonce": secrets.token_hex(16), "id": entry["id"],
                    "instance_uuid": found["instance_uuid"],
                    "file_sha256": found["file_sha256"]})
                if reply.get("unchanged"):
                    backoff.pop(entry["id"], None)
                    continue
                writing = True
                await helper("put", {k: reply[k] for k in ("order", "signature", "content")})
                written += 1
                backoff.pop(entry["id"], None)
                logger.info("coding sessions: credential written for %s", label)
            except (HelperError, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                # one container that is stopped or refused does not stop the others
                problems[label] = str(exc)
                if writing:
                    fails = (waiting["fails"] if waiting else 0) + 1
                    backoff[entry["id"]] = {
                        "fails": fails, "why": str(exc),
                        "until": _monotonic() + min(INTERVAL_S * 2 ** (fails - 1), MAX_WAIT_S)}
    return written


def _have_cryptography() -> bool:
    try:
        return importlib.util.find_spec("cryptography") is not None
    except ImportError:
        return False


def _ready(state_dir: Path) -> tuple[bytes | None, list[str], list[str]]:
    """The signing key if a round can be run, why not, and what else is wrong."""
    warnings = []
    pin = load_pin(state_dir)
    if not _have_cryptography():
        warnings.append("the Python package cryptography is missing: the worker link and "
                        "the controller pin do not work without it")
    if pin is None:
        warnings.append("this worker holds no controller pin")
    if not os.path.exists(HELPER):
        return None, ["the root step has not been run on this host "
                      "(install-collector-helper.sh)"], warnings
    key = load_signing_key(state_dir)
    if key is None:
        return None, ["this worker is not paired"], warnings
    try:
        hub = bytes.fromhex(HUB_KEY_FILE.read_text(encoding="ascii").strip())
    except (OSError, ValueError) as exc:
        return None, [f"cannot read the controller key in {HUB_KEY_FILE}: {exc}"], warnings
    if pin is not None and hashlib.sha256(hub).hexdigest() != pin:
        return None, [f"the key in {HUB_KEY_FILE} does not match the controller this "
                      "worker is pinned to"], warnings
    return key, [], warnings


async def run_forever(controller_url: str, name: str, state_dir: Path) -> None:
    """Nothing happens until the helper is installed and the worker is paired.

    What stands in the way is logged when it first appears and kept in
    ``collector-status.json`` in the state folder.
    """
    backoff: dict = {}
    told: set[str] = set()
    last = None
    while True:
        problems, warnings = [], []
        try:
            key, problems, warnings = _ready(state_dir)
            if key is not None:
                failed: dict = {}
                await provision_once(
                    controller_url, name, key, problems=failed, backoff=backoff)
                problems = [f"{label} not supplied: {why}" for label, why in failed.items()]
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the next round tries again
            problems = [f"round failed: {exc}"]
        for line in [*problems, *warnings]:
            if line not in told:
                # a host that never had the root step is not at fault
                level = logging.INFO if line.startswith("the root step") else logging.WARNING
                logger.log(level, "coding sessions: %s", line)
        told = {*problems, *warnings}
        status = {"problems": problems, "warnings": warnings}
        if status != last:
            try:
                atomic_write_text(Path(state_dir) / STATUS_FILENAME, json.dumps(status))
                last = status
            except OSError as exc:
                logger.warning("coding sessions: cannot write %s: %s", STATUS_FILENAME, exc)
        await asyncio.sleep(INTERVAL_S)
