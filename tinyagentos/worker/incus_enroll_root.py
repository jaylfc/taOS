"""Enrol this host's incus with the controller, with a key limited to one project.

This is the ONE root step of the in-place worker install
(``TAOS_INCUS_ENROLL=1``, see ``scripts/install-worker.sh``). The installer
copies this single file into a root-owned directory, checks it against the
sha256 pinned in the installer and runs it with the system ``python3 -I``, so
nothing the unprivileged ``taos`` user can write is ever run as root. It is
therefore standard library only and imports nothing from ``tinyagentos``.

The join-in-place daemon calls :func:`enrol` too, so there is one way to mint a
controller trust token: always ``--restricted --projects <project>``.

After editing this file, update ``INCUS_ENROLL_SHA256`` in the installer
(``tests/test_install_worker_incus_enroll.py`` fails until it matches).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

CLIENT_NAME = "taos-controller-enroll"
DEFAULT_PROJECT = "taos"
DEFAULT_PORT = 30900
ENROLL_PATH = "/api/cluster/workers/{name}/incus-enroll"
# Set on the projects this step creates. A project without it that already
# holds instances belongs to someone else and is never reconfigured.
OWNER_KEY = "user.taos.managed"

# Every key is explicit: nothing relies on an incus default staying as it is.
PROJECT_CONFIG = {
    "features.images": "true",
    # Containers use the host's default profile (and so its storage pool). A
    # restricted key may only read objects inherited from ``default``.
    "features.profiles": "false",
    "features.storage.volumes": "true",
    "restricted": "true",
    "restricted.containers.privilege": "unprivileged",
    "restricted.containers.nesting": "block",
    "restricted.containers.lowlevel": "block",
    "restricted.containers.interception": "block",
    "restricted.devices.disk": "managed",
    # A proxy device connects from the HOST side as root, to any target,
    # including the incus admin socket. Allowing it would undo every limit here.
    "restricted.devices.proxy": "block",
    "restricted.devices.gpu": "allow",
    "restricted.devices.nic": "managed",
    "restricted.devices.unix-char": "block",
    "restricted.devices.unix-block": "block",
    "restricted.devices.unix-hotplug": "block",
    "restricted.devices.usb": "block",
    "restricted.devices.pci": "block",
    "restricted.devices.infiniband": "block",
    # taOS snapshots agents, and a restricted key cannot turn this on later.
    "restricted.snapshots": "allow",
}


class Refused(Exception):
    """Enrolment is refused; the message says why. It never holds a token."""


def run_command(argv: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        argv, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _incus(run, *args: str, what: str) -> str:
    code, out, err = run(["incus", *args])
    if code != 0:
        raise Refused(f"{what}: {(err or out).strip()[:400]}")
    return out


def _incus_json(run, *args: str, what: str) -> list:
    out = _incus(run, *args, "--format=json", what=what)
    try:
        rows = json.loads(out or "[]")
    except ValueError as exc:
        raise Refused(f"{what}: unreadable incus output ({exc})") from exc
    if not isinstance(rows, list):
        raise Refused(f"{what}: unreadable incus output (not a list)")
    return rows


def check_project_name(project: str) -> str:
    if project == "default" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", project or ""):
        raise Refused(
            f"refusing an unrestricted incus trust key: project {project!r} "
            "is not a dedicated taOS project"
        )
    return project


def _default_networks(run) -> str:
    """The incus-managed networks the host's default profile uses.

    Without ``restricted.networks.access`` a restricted key can create new
    bridges in the default project, so the list is always set.
    """
    rows = _incus_json(run, "profile", "list", "--project", "default", what="cannot read the default profile")
    names = set()
    for profile in rows:
        if profile.get("name") != "default":
            continue
        for device in (profile.get("devices") or {}).values():
            if device.get("type") == "nic" and device.get("network"):
                names.add(device["network"])
    if not names:
        raise Refused(
            "the default incus profile has no incus-managed network; set one up "
            "(incus admin init) and run this again"
        )
    return ",".join(sorted(names))


def ensure_project(project: str, *, run=run_command, say=print) -> None:
    """Create *project* restricted, or bring our own project back to it.

    Writes only what differs, so a second run changes nothing.
    """
    check_project_name(project)
    rows = _incus_json(run, "project", "list", what="cannot list incus projects")
    wanted = {**PROJECT_CONFIG, "restricted.networks.access": _default_networks(run)}
    found = next((p for p in rows if p.get("name") == project), None)
    if found is None:
        args = ["project", "create", project]
        for key, value in {**wanted, OWNER_KEY: "true"}.items():
            args += ["-c", f"{key}={value}"]
        _incus(run, *args, what=f"cannot create incus project {project!r}")
        say(f"created the restricted incus project {project!r}")
        return
    config = found.get("config") or {}
    if config.get(OWNER_KEY) != "true":
        if any("/instances/" in str(u) for u in found.get("used_by") or []):
            raise Refused(
                f"incus project {project!r} already exists, holds instances and was "
                "not created by taOS; choose another name (TAOS_INCUS_PROJECT)"
            )
        wanted[OWNER_KEY] = "true"
    changes = [f"{k}={v}" for k, v in wanted.items() if config.get(k, "") != v]
    if changes:
        _incus(run, "project", "set", project, *changes, what=f"cannot restrict incus project {project!r}")
        say(f"restricted the incus project {project!r}")


def check_listener_address(address: str, port: int) -> str:
    if not 30000 <= port <= 32767:
        raise Refused(f"port {port} is outside the taOS safe range 30000-32767")
    try:
        ip = ipaddress.ip_address(address)
    except ValueError as exc:
        raise Refused(f"{address!r} is not a single IP address") from exc
    if ip.is_unspecified:
        raise Refused(f"{address!r} is a wildcard; the listener binds one address only")
    host = f"[{address}]" if ip.version == 6 else address
    return f"{host}:{port}"


def route_address(controller_url: str) -> str:
    """The local address used to reach the controller (what the worker registers)."""
    url = urlsplit(controller_url)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((url.hostname or "", url.port or 80))
            return sock.getsockname()[0]
    except OSError as exc:
        raise Refused(f"no route to the controller: {exc}") from exc


def record_port(ports_file: Path, port: int) -> None:
    """Record the listener port in the machine registry, once."""
    try:
        text = ports_file.read_text()
    except FileNotFoundError:
        text = ""
    for line in text.splitlines():
        fields = line.split("\t")
        if fields[0] == str(port):
            if len(fields) > 1 and fields[1] == "taos-incus":
                return
            raise Refused(f"port {port} is already listed for another service in {ports_file}")
    ports_file.parent.mkdir(parents=True, exist_ok=True)
    with ports_file.open("a") as handle:
        handle.write(f"{port}\ttaos-incus\tworker incus listener\n")


def ensure_listener(want: str, *, replace: bool = False, run=run_command, say=print) -> None:
    current = _incus(run, "config", "get", "core.https_address", what="cannot read the incus listener").strip()
    if current == want:
        return
    if current and not replace:
        raise Refused(
            f"core.https_address is already {current!r} and may serve other "
            "clients; set TAOS_INCUS_REPLACE_LISTENER=1 to replace it"
        )
    _incus(run, "config", "set", f"core.https_address={want}", what="cannot set the incus listener")
    say(f"incus listener set to {want}")


def read_key(state_dir: Path) -> bytes:
    """Read the worker's signing key. The state dir is writable by ``taos``,
    so a symlink or anything but a small regular file is refused."""
    path = Path(state_dir) / "signing_key"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise Refused(f"not_paired: no readable signing key at {path} ({exc.strerror})") from exc
    with os.fdopen(fd, "rb") as handle:
        key = handle.read(4097)
    if not key or len(key) > 4096:
        raise Refused(f"not_paired: {path} is not a signing key")
    return key


def signed_headers(key: bytes, name: str, path: str, body: bytes) -> dict:
    """The worker HMAC headers (same string as ``worker.pairing``)."""
    stamp = str(int(time.time()))
    message = f"{stamp}.POST.{path}.{hashlib.sha256(body).hexdigest()}".encode()
    return {
        "X-TAOS-Worker-Name": name,
        "X-TAOS-Timestamp": stamp,
        "X-TAOS-Signature": hmac.new(key, message, hashlib.sha256).hexdigest(),
        "content-type": "application/json",
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def http_post(url: str, body: bytes, headers: dict) -> tuple[int, str]:
    # No proxy and no redirects: the body can hold a trust token.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with opener.open(request, timeout=150) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        raise Refused(f"cannot reach the controller: {exc}") from exc


def remove_open_trust(project: str, fingerprint: str, *, run=run_command, say=print) -> int:
    """Remove taOS trust entries that are not limited to exactly *project*.

    While one exists, incus keeps trusting the controller's certificate without
    limits and a new restricted token is never used.
    """
    removed = 0
    for cert in _incus_json(run, "config", "trust", "list", what="cannot list incus trust entries"):
        ours = cert.get("name") in (CLIENT_NAME, "controller-enroll") or (
            fingerprint and cert.get("fingerprint") == fingerprint
        )
        if not ours or (cert.get("restricted") and cert.get("projects") == [project]):
            continue
        _incus(run, "config", "trust", "remove", cert["fingerprint"], what="cannot remove an unrestricted trust entry")
        say(f"removed the unrestricted trust entry {cert.get('name')!r} ({cert['fingerprint'][:12]})")
        removed += 1
    return removed


def _mint_token(project: str, run) -> str:
    code, out, err = run(
        ["incus", "config", "trust", "add", CLIENT_NAME, "--restricted", "--projects", project]
    )
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    token = lines[-1] if lines else ""
    if code != 0 or not token or " " in token:
        # stdout is left out on purpose: it is where the token is printed.
        raise Refused(f"trust token failed: {err.strip()[:300]}")
    return token


def _token_pending(run) -> bool:
    # stdout holds the tokens themselves: only the name column is looked at.
    out = _incus(run, "config", "trust", "list-tokens", "--format=csv", what="cannot list pending incus tokens")
    return any(line.split(",")[0] == CLIENT_NAME for line in out.splitlines())


def _revoke_pending(run) -> None:
    code, _out, err = run(["incus", "config", "trust", "revoke-token", CLIENT_NAME])
    if code != 0 and _token_pending(run):  # it also fails when none is pending
        raise Refused(f"cannot revoke the pending incus trust token: {err.strip()[:300]}")


def enrol(
    controller_url: str,
    name: str,
    incus_url: str,
    state_dir: Path,
    *,
    project: str = DEFAULT_PROJECT,
    run=run_command,
    post=http_post,
    say=print,
    register_timeout: float = 90.0,
    sleep=time.sleep,
) -> str:
    """Enrol this host; returns ``"enrolled"`` or ``"already"``.

    Raises :class:`Refused` with the reason. Nothing is sent to the controller
    unless the restricted project is in place.
    """
    key = read_key(state_dir)
    ensure_project(project, run=run, say=say)
    path = ENROLL_PATH.format(name=name)
    url = controller_url.rstrip("/") + path
    base = {"incus_url": incus_url, "incus_project": project}

    def send(extra: dict) -> tuple[int, str]:
        body = json.dumps({**base, **extra}).encode()
        return post(url, body, signed_headers(key, name, path, body))

    deadline = time.monotonic() + register_timeout
    while True:
        status, text = send({"check_only": True})
        # 404: the worker service has not registered yet.
        if status != 404 or time.monotonic() >= deadline:
            break
        sleep(2)
    if status == 422:
        raise Refused("the controller does not support restricted enrolment yet; update taOS on it")
    if status // 100 != 2:
        raise Refused(f"the controller answered HTTP {status}: {text[:300]}")
    try:
        answer = json.loads(text)
    except ValueError:
        answer = {}
    if not isinstance(answer, dict) or "enrolled" not in answer:
        raise Refused("the controller does not support restricted enrolment yet; update taOS on it")

    removed = remove_open_trust(project, str(answer.get("client_fingerprint") or ""), run=run, say=say)
    if answer["enrolled"] is True and not removed:
        if _token_pending(run):  # left over from a run that could not revoke it
            _revoke_pending(run)
        return "already"

    _revoke_pending(run)
    token = _mint_token(project, run)
    try:
        status, text = send({"token": token})
        if status // 100 != 2:
            raise Refused(
                f"the controller refused the enrolment (HTTP {status}): "
                f"{text.replace(token, '<token>')[:400]}"
            )
    finally:
        # Unused when the controller already held a restricted certificate or
        # the request failed; no token stays redeemable either way.
        _revoke_pending(run)
    return "enrolled"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrol this host's incus with a project-limited key (root).")
    parser.add_argument("controller")
    parser.add_argument("--name", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--project", default=DEFAULT_PROJECT)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--ports-file", default="/etc/taos/ports.tsv")
    parser.add_argument("--replace-listener", action="store_true")
    args = parser.parse_args(argv)
    try:
        address = route_address(args.controller)
        want = check_listener_address(address, args.port)
        read_key(Path(args.state_dir))  # not paired: change nothing on this host
        ensure_project(args.project)
        record_port(Path(args.ports_file), args.port)
        ensure_listener(want, replace=args.replace_listener)
        result = enrol(
            args.controller, args.name, f"https://{want}", Path(args.state_dir),
            project=args.project,
        )
    except (Refused, OSError, subprocess.TimeoutExpired) as exc:
        # TimeoutExpired prints the argv, which never holds the token.
        print(f"incus enrolment refused: {exc}", file=sys.stderr)
        return 1
    if result == "already":
        print("already enrolled with a restricted key: nothing changed")
    else:
        print(f"enrolled: the controller is limited to the incus project {args.project!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
