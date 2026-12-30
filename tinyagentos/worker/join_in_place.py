"""Join-in-place worker mode: join a controller WITHOUT the worker LXC.

A machine that already runs engines (a desktop with a GPU box, a review node,
an image-generation server) joins a taOS controller as a worker in place: no
privileged worker LXC, no install-worker.sh, no nested incus. The machine pairs
with the controller over the existing manual-PIN flow, advertises the engines
already running on it, and enrolls its own incus daemon as a controller remote
with a pinned certificate, so the controller can manage this machine's incus
containers from then on.

Design note: docs/design/join-in-place-worker-mode.md (the PR body carries the
same text). Card: queue item 2 (lead msg 10113), prerequisite of the
taosdesktop-to-Pi migration.

The three steps are the three functions below, each reusing machinery that
already exists and is tested on its own:

1. ``pair_join_controller`` - the manual-PIN round-trip
   (``worker.pairing.run_manual_pairing``: show address + PIN, poll
   manual-claim, persist the signing key 0600). Idempotent: a key already in
   the state dir means this machine paired before.
2. ``advertise_engines`` - the live backend list the ``WorkerAgent`` probe
   discovered (defaults + TAOS_EXTRA_BACKENDS + the worker manifest), which is
   what rides in the signed registration and every heartbeat.
3. ``enroll_incus_remote`` - generate a one-time incus trust token on this host
   and POST the signed ``/api/cluster/workers/{name}/incus-enroll`` with the
   machine's incus HTTPS URL. The controller runs ``incus remote add ...
   --accept-certificate`` (tinyagentos.containers.remote_add), pinning this
   machine's certificate. The controller's privileged-LXC check only flags
   ``degraded``; a join-in-place machine has no worker LXC and enrolls clean.

The HTTP client is injected so tests drive every round-trip without real HTTP
(the repo convention). The incus CLI is reached only through
``tinyagentos.containers.remote_generate_token`` / ``remote_add``, which run
the ``incus`` binary and are stubbed in tests.
"""
from __future__ import annotations

import json as _json
import logging
import os
import socket
from pathlib import Path

from tinyagentos import containers
from tinyagentos.containers import remote_generate_token
from tinyagentos.worker.pairing import (
    key_path,
    load_signing_key,
    run_manual_pairing,
    sign_request_headers,
)
from tinyagentos.worker.key_probe import probe_existing_key

logger = logging.getLogger(__name__)

# The signed enrollment endpoint, same path the worker installer uses.
INCUS_ENROLL_PATH = "/api/cluster/workers/{name}/incus-enroll"

# taOS safe host-port range (Jay's rule; routes/first_run.py). The incus HTTPS
# endpoint a join-in-place machine enrolls lives here, never on the incus
# default (:8443, a popular port).
SAFE_PORT_MIN = 30000
SAFE_PORT_MAX = 32767
DEFAULT_INCUS_PORT = 30900


async def pair_join_controller(
    client,
    controller_url: str,
    name: str,
    worker_url: str,
    state_dir: Path,
    *,
    poll_interval: float = 3.0,
    timeout: float = 600.0,
    print_fn=print,
    probe_existing: bool = False,
) -> dict:
    """Pair this machine with the controller over the manual-PIN flow.

    Returns {"status": "paired", "signing_key": key}. The signing key is
    persisted in state_dir (0600) by run_manual_pairing; a key already
    present means this machine paired before and no round-trip runs.
    With *probe_existing* one signed request checks an existing key first.
    """
    existing = load_signing_key(state_dir)
    if existing is not None:
        if not probe_existing:
            return {"status": "paired", "signing_key": existing}
        probe = await probe_existing_key(client, controller_url, name, existing)
        if probe["status"] == "accepted":
            try:
                # The running sign-in service may hold this key as refused: the
                # new time on the file makes it ask the hub again.
                os.utime(key_path(Path(state_dir)))
            except OSError as exc:
                print_fn(f"The key file could not be marked as accepted ({exc}). "
                         "Restart taos-node-signin if apps still ask you to sign in.")
            return {"status": "paired", "signing_key": existing}
        if probe["status"] == "refused":
            print_fn("This device is no longer known by the hub. Starting pairing again.")
            key = await run_manual_pairing(
                client,
                controller_url,
                name,
                worker_url,
                state_dir,
                poll_interval=poll_interval,
                timeout=timeout,
                print_fn=print_fn,
                force_new=True,
            )
            return {"status": "paired", "signing_key": key, "repaired": True}
        raise RuntimeError(probe.get("error") or "hub not reachable")

    key = await run_manual_pairing(
        client,
        controller_url,
        name,
        worker_url,
        state_dir,
        poll_interval=poll_interval,
        timeout=timeout,
        print_fn=print_fn,
    )
    return {"status": "paired", "signing_key": key}


async def advertise_engines(agent) -> list[dict]:
    """Return the engines already running on this host.

    ``agent`` is a ``WorkerAgent`` (or anything exposing ``detect_backends``).
    The probe reports defaults + ``TAOS_EXTRA_BACKENDS`` + the worker manifest,
    live: a backend answers or it is not advertised. A backend explicitly marked
    ``stopped`` is kept (the controller shows declared-but-stopped engines), and
    a backend without a type is never advertised (it would be un-routable).

    ``WorkerAgent.register`` already embeds ``detect_backends()`` in the
    registration + every heartbeat; ``join_in_place`` calls this so the
    registered engine list is visible at join time (and so hosts whose agent
    does not probe on its own still advertise through ``extra_backends``).
    """
    backends = await agent.detect_backends()
    out = []
    for b in backends or []:
        if not isinstance(b, dict) or not b.get("type"):
            continue
        out.append(b)
    return out


async def enroll_incus_remote(
    client,
    controller_url: str,
    name: str,
    incus_url: str,
    state_dir: Path,
    *,
    client_name: str = "taos-controller-enroll",
) -> dict:
    """Enroll this machine's incus daemon as a controller remote.

    Generates a one-time trust token on this host
    (``incus config trust add``) and POSTs the signed
    ``/api/cluster/workers/{name}/incus-enroll`` with the incus HTTPS URL +
    token. The controller pins this machine's certificate when it runs
    ``incus remote add --accept-certificate``.

    Fail closed: no signing key means no enrollment (nothing is sent). A
    non-2xx controller answer raises, so the caller sees the rejection.
    """
    key = load_signing_key(state_dir)
    if key is None:
        logger.error(
            "not paired: no signing key at %s; pair before enrolling incus",
            state_dir,
        )
        return {"enrolled": False, "error": "not_paired"}

    token_result = await remote_generate_token(client_name)
    if not token_result.get("success") or not token_result.get("token"):
        return {
            "enrolled": False,
            "error": f"trust token failed: {token_result.get('output', '')}",
        }
    token = token_result["token"]

    path = INCUS_ENROLL_PATH.format(name=name)
    body = _json.dumps({"incus_url": incus_url, "token": token}).encode()
    headers = sign_request_headers(key, name, "POST", path, body)
    headers["content-type"] = "application/json"

    controller_url = controller_url.rstrip("/")
    resp = await client.post(f"{controller_url}{path}", content=body, headers=headers)
    if resp.status_code // 100 != 2:
        raise RuntimeError(
            f"incus-enroll rejected with HTTP {resp.status_code}: {resp.text[:300]}"
        )
    return {"enrolled": True}


def _safe_port(port: int) -> bool:
    return SAFE_PORT_MIN <= port <= SAFE_PORT_MAX


# Addresses that bind the listener on every interface (LAN, Tailscale, any
# bridge). The fix round (msg 10116 item 1) binds ONE address instead.
_WILDCARD_ADDRESSES = {"", "*", "0.0.0.0", "::", "[::]"}


def _check_bind_address(address: str) -> str | None:
    """Validate a single bind address. Returns an error message or None.

    The listener must bind ONE address - the local address the controller
    reaches this machine on - never a wildcard: "" / 0.0.0.0 / :: / * /
    :port expose the endpoint on every interface. A hostname is not an
    address either; the route to the controller resolves to an IP.
    """
    import ipaddress

    addr = (address or "").strip()
    if addr in _WILDCARD_ADDRESSES or addr.startswith(":"):
        return (
            f"address {address!r} is a wildcard: the listener would bind every "
            "interface. Pass the single local address the controller reaches "
            "this machine on (resolved from the route, or --incus-address)."
        )
    try:
        ipaddress.ip_address(addr)
    except ValueError:
        return (
            f"address {address!r} is not a single IP address (a wildcard or a "
            "hostname is not accepted): pass the local address the controller "
            "reaches this machine on."
        )
    return None


def _lan_ip_for(controller_url: str) -> str:
    """The source address the kernel would use to reach the controller.

    Same preference as install-worker.sh: the address toward the controller,
    so docker0 / incusbr0 / tunnel addresses the controller cannot reach back
    on are not picked. Falls back to loopback when no route resolves.
    """
    from urllib.parse import urlsplit

    host = urlsplit(controller_url).hostname or ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((host or "8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:  # noqa: BLE001
        return "127.0.0.1"


async def ensure_incus_listener(
    port: int,
    address: str,
    *,
    replace: bool = False,
) -> dict:
    """Point the local incus daemon's HTTPS listener at ONE safe-range address.

    Fix round (msg 10116, security): ``address`` is the single local address
    the controller reaches this machine on. The set value is
    ``<address>:<port>`` - never the wildcard ``:<port>`` (an earlier round
    bound every interface: LAN, Tailscale, any bridge). Wildcard and
    non-IP addresses are refused before any incus call.

    No clobber (msg 10116 item 2): if ``core.https_address`` is already set
    to something else, this refuses (an existing listener may serve other
    clients) unless ``replace`` is passed. A listener already on
    ``<address>:<port>`` is left alone. Returns ``{"ok": bool, "detail": str}``.
    """
    if not _safe_port(port):
        return {"ok": False, "detail": f"port {port} outside safe range {SAFE_PORT_MIN}-{SAFE_PORT_MAX}"}
    addr_err = _check_bind_address(address)
    if addr_err is not None:
        return {"ok": False, "detail": addr_err}

    want = f"{address}:{port}"
    code, out = await containers._run(["incus", "config", "get", "core.https_address"])
    current = out.strip() if code == 0 else ""
    if current == want:
        return {"ok": True, "detail": f"listener already on {want}"}
    if current and not replace:
        return {
            "ok": False,
            "detail": (
                f"core.https_address is already set to {current!r}; refusing to "
                f"replace an existing listener (it may serve other clients). "
                "Pass --replace-incus-listener to replace it with "
                f"{want!r}."
            ),
        }
    code, out = await containers._run(["incus", "config", "set", f"core.https_address={want}"])
    if code != 0:
        return {"ok": False, "detail": f"incus config set failed: {out.strip()[:200]}"}
    return {"ok": True, "detail": f"listener set to {want}"}


async def join_in_place(
    client,
    controller_url: str,
    name: str,
    state_dir: Path,
    *,
    incus_port: int = DEFAULT_INCUS_PORT,
    incus_address: str | None = None,
    replace_incus_listener: bool = False,
    advertise_ip: str | None = None,
    agent=None,
    print_fn=print,
    configure_listener: bool = True,
) -> dict:
    """Pair this machine, put the incus listener up, and report the engines.

    Does NOT register the worker with the controller: registration is the
    ``WorkerAgent`` loop's job (``agent.register``), and the controller's
    incus-enroll route 404s until the worker is registered. The caller
    registers first, then enrolls via ``enroll_incus_remote``.

    The incus listener binds ONE address (fix round, msg 10116): the route's
    local address toward the controller, or ``incus_address`` when given
    explicitly - never a wildcard.

    Returns a status dict: ``worker_url`` (what the agent advertises),
    ``pair``, ``incus_listener`` (ok + detail), ``incus_address`` (the single
    bound address), ``engines`` (live backend list, empty when no agent was
    passed).
    """
    advertise_ip = advertise_ip or _lan_ip_for(controller_url)
    # The listener binds the same single address the worker advertises on:
    # the local address the controller reaches this machine on (fix round,
    # msg 10116 item 1). An explicit --incus-address overrides.
    incus_address = incus_address or advertise_ip
    worker_url = f"http://{advertise_ip}"
    result: dict = {"worker_url": worker_url, "incus_address": incus_address}

    pair = await pair_join_controller(
        client, controller_url, name, worker_url, state_dir, print_fn=print_fn,
    )
    result["pair"] = pair

    if configure_listener:
        listener = await ensure_incus_listener(
            incus_port, incus_address, replace=replace_incus_listener,
        )
    else:
        # --no-incus-enroll: leave this host's incus configuration alone.
        listener = {"ok": False, "detail": "skipped (--no-incus-enroll)"}
    result["incus_listener"] = listener
    result["incus_port"] = incus_port

    engines = await advertise_engines(agent) if agent is not None else []
    result["engines"] = engines
    return result


async def run_join_in_place_daemon(
    controller_url: str,
    name: str | None = None,
    state_dir: Path | None = None,
    *,
    incus_port: int = DEFAULT_INCUS_PORT,
    incus_address: str | None = None,
    replace_incus_listener: bool = False,
    advertise_ip: str | None = None,
    extra_capabilities: list[str] | None = None,
    enroll_incus: bool = True,
) -> None:
    """Run the join-in-place host service until interrupted.

    The small host service the card names: pair over the manual-PIN flow, put
    the incus listener on a safe-range port and enroll it, then run the
    ``WorkerAgent`` loop that advertises the engines already running
    (registration + heartbeats). No worker LXC, no root, no install-worker.sh.

    Pairing blocks until the controller owner approves (the PIN is printed);
    after that the agent loop runs forever, re-registering on controller
    restarts and entering needs-re-pair on a revoked key (agent.run).
    """
    import httpx

    from tinyagentos.worker.agent import WorkerAgent
    from tinyagentos.worker.pairing import default_state_dir

    state_dir = state_dir or default_state_dir()
    name = name or _default_name()

    async with httpx.AsyncClient(timeout=15) as client:
        result = await join_in_place(
            client,
            controller_url,
            name,
            state_dir,
            incus_port=incus_port,
            incus_address=incus_address,
            replace_incus_listener=replace_incus_listener,
            advertise_ip=advertise_ip,
            configure_listener=enroll_incus,
        )
    print(f"[join] paired as '{name}' -> {controller_url}")
    print(f"[join] worker url: {result['worker_url']}")

    agent = WorkerAgent(
        controller_url,
        name=name,
        state_dir=state_dir,
        advertise_url=result["worker_url"],
        extra_capabilities=extra_capabilities,
    )

    # Register BEFORE enrolling incus: the controller's incus-enroll route
    # 404s until the worker is registered, and registration is what advertises
    # the engines already running on this host. register() re-reads the
    # signing key from disk, so the key pairing just persisted is picked up.
    reg = await agent.register()
    if reg is not True:
        print(
            f"[join] registration not confirmed ({reg!r}); the agent loop will "
            "keep retrying"
        )
    else:
        engines = result.get("engines") or await advertise_engines(agent)
        print(
            "[join] registered; engines advertised: "
            f"{[b.get('name') for b in engines]}"
        )

    # Worker registered -> enroll the incus remote (pinned certificate).
    # The enroll URL uses the SAME single address the listener bound to (fix
    # round, msg 10116 item 1), so the controller's host-match check against
    # the registered worker address passes. Skipped cleanly when no safe-range
    # listener is available (incus absent, refused address, existing listener):
    # the machine still pairs and advertises engines.
    listener = result.get("incus_listener", {})
    if not enroll_incus:
        print("[join] incus enrollment skipped (--no-incus-enroll)")
    elif listener.get("ok"):
        incus_url = f"https://{result['incus_address']}:{result['incus_port']}"
        async with httpx.AsyncClient(timeout=15) as client:
            enroll = await enroll_incus_remote(
                client, controller_url, name, incus_url, state_dir,
            )
        if enroll.get("enrolled"):
            print("[join] incus remote enrolled (pinned certificate)")
        else:
            print(f"[join] incus remote not enrolled: {enroll.get('error')}")
    else:
        print(f"[join] incus listener unavailable: {listener.get('detail')}")

    try:
        await agent.run()
    except KeyboardInterrupt:
        agent.stop()


async def run_pair_only(
    controller_url: str,
    name: str | None = None,
    state_dir: Path | None = None,
    *,
    advertise_ip: str | None = None,
    probe_existing: bool = False,
) -> dict:
    """Pair this machine in the foreground and return; never registers.

    The installer runs this before the service starts so the PIN shows on its
    terminal. If a key exists, one signed request checks whether the hub still
    accepts it. A refused key starts a new pairing; a hub or clock error exits
    with the reason and no new pairing.
    """
    import httpx

    from tinyagentos.worker.pairing import default_state_dir

    state_dir = state_dir or default_state_dir()
    name = name or _default_name()
    advertise_ip = advertise_ip or _lan_ip_for(controller_url)
    async with httpx.AsyncClient(timeout=15) as client:
        result = await pair_join_controller(
            client, controller_url, name, f"http://{advertise_ip}", state_dir,
            probe_existing=probe_existing,
        )
    print(f"[join] paired as '{name}' -> {controller_url}")
    # Flush before returning so the pairing output (PIN + result) reaches a
    # redirected file / pipe before the process exits (fix round item F3).
    try:
        import sys

        sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass
    return result


def _default_name() -> str:
    import socket

    return socket.gethostname()