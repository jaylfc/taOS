"""Keeps the containers of this worker able to start coding sessions.

Beside ``collector_provision`` and in a loop of its own, because installing the
program in a container takes time and the collectors must not wait for it. Like
there, the root helper believes only what the controller signed; this carries
messages between the two and reads what the helper finds.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.session_collector.pinning import pinned_context
from tinyagentos.worker import collector_provision as base
from tinyagentos.worker.collector_provision import INTERVAL_S, LIST_PATH, MAX_WAIT_S, HelperError, run_helper

logger = logging.getLogger(__name__)

PURPOSE = "session-start"
VERSION_FILE = Path("/etc/taos/collector/version")  # written by the root step, last
STATUS_FILENAME = "session-places-status.json"
CREDENTIAL_PATH = "/api/cluster/session-place/credential"
SETUP_PATH = "/api/cluster/session-place/setup"
RESULT_PATH = "/api/cluster/session-place/setup-result"
NEEDS_ROOT_STEP = "the root step has to be run again on this host (install-collector-helper.sh)"
_NEEDED = 2
_monotonic = time.monotonic


class NotNow(Exception):
    """The controller did not give what was asked for; it says why."""


class NotYet(NotNow):
    """In the next round."""


def helper_is_new_enough() -> bool:
    try:
        return int(VERSION_FILE.read_text(encoding="ascii")) >= _NEEDED
    except (OSError, ValueError):
        return False


def _only_here(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


class Round:
    def __init__(self, client: httpx.AsyncClient, secure: str, key: bytes, name: str, signed: dict, helper):
        self._client, self._secure, self._key, self._name = client, secure, key, name
        self._signed, self._helper = signed, helper
        self.has_set_up = False

    async def _ask(self, path: str, **body) -> dict:
        try:
            return await base._post(self._client, self._secure, path, self._key, self._name, {"nonce": secrets.token_hex(16), **body})
        except httpx.HTTPStatusError as exc:
            raise NotNow(f"the controller answered {exc.response.status_code}") from None

    async def _do(self, do: str, order: dict) -> str:
        """What is missing in the container, or ""."""
        return (await self._helper(do, {k: order[k] for k in ("order", "signature")})).get("missing", "")

    async def _set_up(self, entry: dict, found: dict) -> None:
        self.has_set_up = True
        order = await self._ask(SETUP_PATH, id=entry["id"], instance_uuid=found["instance_uuid"], do="setup", address=self._secure)
        try:
            missing = await self._do("setup", order)
        except HelperError:
            try:  # so the page has a reason, and the next try is not an hour away
                await self._ask(RESULT_PATH, id=entry["id"], result="unfinished")
            except (NotNow, httpx.HTTPError, ValueError) as exc:
                logger.warning("starting sessions: the controller was not told of a setup that failed: %s", exc)
            raise
        await self._ask(RESULT_PATH, id=entry["id"], result=missing or "ok")
        if missing:
            raise NotNow(f"it cannot be set up: {missing}")

    async def supply(self, entry: dict) -> bool:
        """One container. True if something was written there."""
        found = await self._helper("state", {"answer": self._signed, "id": entry["id"], "purpose": PURPOSE})
        wrote, late = False, None
        # The second is written last, so a setup that was cut off counts as none.
        if not found["program_sha256"] == found["installed_sha256"] == found["program_wanted"]:
            if self.has_set_up:  # one in a round: the signed list lives five minutes
                late = NotYet("waits for its turn to be set up")
            else:
                try:
                    await self._set_up(entry, found)
                    wrote = True
                except (NotNow, HelperError) as exc:
                    late = exc
            if late is not None and not found["program_sha256"]:
                raise late  # nothing there could use a credential
        elif found["address_sha256"] != hashlib.sha256(f"{self._secure}\n".encode()).hexdigest():
            try:
                order = await self._ask(SETUP_PATH, id=entry["id"], instance_uuid=found["instance_uuid"], do="address", address=self._secure)
                if await self._do("address", order):
                    late = NotNow("its address could not be written")
                wrote = late is None
            except (NotNow, HelperError) as exc:
                late = exc
        # Also when that failed: the older program there needs its credential.
        reply = await self._ask(CREDENTIAL_PATH, id=entry["id"], instance_uuid=found["instance_uuid"],
                                file_sha256=found["file_sha256"], helper_version=str(found["helper_version"]))
        if not reply.get("unchanged"):
            await self._helper("put", {k: reply[k] for k in ("order", "signature", "content")})
            wrote = True
        if late is not None:
            raise late
        return wrote


async def supply_once(controller_url: str, name: str, key: bytes, *, helper=run_helper, transport=None,
                      problems: dict | None = None, backoff: dict | None = None) -> int:
    """One round; how many containers something was written in. ``problems`` and
    ``backoff`` as in ``collector_provision.provision_once``."""
    problems, backoff = {} if problems is None else problems, {} if backoff is None else backoff
    nonce = secrets.token_hex(16)
    async with httpx.AsyncClient(timeout=15, transport=transport) as plain:
        answer = await base._post(plain, controller_url.rstrip("/"), LIST_PATH, key, name, {"nonce": nonce})
    listed = base._ours(answer, name, nonce)
    entries = [e for e in listed.get("files", ()) if PURPOSE in e["purposes"]]  # an older controller has none
    if not entries:
        return 0
    host = urlsplit(controller_url).hostname or ""
    if _only_here(host):
        raise ValueError("this worker reaches the controller at an address of this machine only; no container can use it")
    host = f"[{host}]" if ":" in host else host
    secure = f"https://{host}:{int(listed['tls_port'])}"
    try:
        context = pinned_context(listed["server_cert_fingerprint"])
    except SystemExit as exc:
        raise ValueError(str(exc)) from None
    written = 0
    async with httpx.AsyncClient(timeout=15, verify=context, transport=transport) as client:
        this = Round(client, secure, key, name, {k: answer[k] for k in ("body", "signature")}, helper)
        for entry in entries:
            label, waiting = str(entry.get("name")), backoff.get(entry["id"])
            if waiting and _monotonic() < waiting["until"]:
                problems[label] = waiting["why"]
                continue
            if listed["expires"] - time.time() < 30:
                break  # the rest with a new list
            try:
                written += await this.supply(entry)
                backoff.pop(entry["id"], None)
            except (NotNow, HelperError, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                problems[label] = str(exc)
                if isinstance(exc, NotYet):
                    continue
                fails = (waiting["fails"] if waiting else 0) + 1
                backoff[entry["id"]] = {"fails": fails, "why": str(exc),
                                        "until": _monotonic() + min(INTERVAL_S * 2 ** (fails - 1), MAX_WAIT_S)}
    return written


async def run_forever(controller_url: str, name: str, state_dir: Path) -> None:
    """Nothing is asked for until the root step has left a helper that can do it."""
    backoff: dict = {}
    last, told = None, set()
    while True:
        try:
            key, problems, _warnings = base._ready(state_dir)
            if key is not None:
                if helper_is_new_enough():
                    failed: dict = {}
                    await supply_once(controller_url, name, key, problems=failed, backoff=backoff)
                    problems = [f"{label}: {why}" for label, why in failed.items()]
                else:
                    problems = [NEEDS_ROOT_STEP]
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the next round tries again
            problems = [f"round failed: {exc}"]
        for line in problems:
            if line not in told:
                level = logging.INFO if line.startswith("the root step") else logging.WARNING
                logger.log(level, "starting sessions: %s", line)
        told = set(problems)
        if problems != last:
            try:
                atomic_write_text(Path(state_dir) / STATUS_FILENAME, json.dumps({"problems": problems}))
                last = problems
            except OSError as exc:
                logger.warning("starting sessions: cannot write %s: %s", STATUS_FILENAME, exc)
        await asyncio.sleep(INTERVAL_S)
