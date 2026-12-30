"""Worker-side pairing utilities.

Handles the announce -> admin-confirm -> claim flow, key persistence,
and request signing. The HMAC signing string and headers must byte-match
tinyagentos.cluster.worker_auth:

    message = f"{timestamp}.{METHOD}.{path}.{sha256(body).hexdigest()}"
    headers: X-TAOS-Worker-Name, X-TAOS-Timestamp, X-TAOS-Signature
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import sys
import time
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_bytes

logger = logging.getLogger(__name__)

# Unambiguous alphabet: strips 0/O/1/I/l to reduce transcription errors.
_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz"


def default_state_dir() -> Path:
    """Return the default directory for persisting worker state.

    Priority:
      1. $TAOS_WORKER_STATE_DIR (explicit override)
      2. $XDG_STATE_HOME/taos-worker  (POSIX)
      3. %LOCALAPPDATA%/taos-worker   (Windows)
      4. ~/.local/state/taos-worker   (POSIX fallback)
    """
    override = os.environ.get("TAOS_WORKER_STATE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        return Path(base) / "taos-worker"
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / "taos-worker"
    return Path.home() / ".local" / "state" / "taos-worker"


def key_path(state_dir: Path) -> Path:
    """Return the path for the 32-byte signing key file."""
    return state_dir / "signing_key"


def load_signing_key(state_dir: Path) -> bytes | None:
    """Return the persisted signing key, or None if absent."""
    p = key_path(state_dir)
    try:
        key = p.read_bytes()
    except FileNotFoundError:
        return None
    # An empty file is what a failed earlier write leaves: treat it as no key,
    # so the worker pairs again instead of being stuck.
    return key or None


def save_signing_key(state_dir: Path, key: bytes) -> None:
    """Persist the signing key with restricted permissions (0600 on POSIX)."""
    state_dir.mkdir(parents=True, exist_ok=True)
    p = key_path(state_dir)
    if sys.platform == "win32":
        p.write_bytes(key)
        return
    # Written whole and durably to a temp file created 0600, then renamed over
    # the key: never readable by other accounts, and never a short or empty
    # key left behind by a failed write.
    atomic_write_bytes(p, key, mode=0o600)

def generate_pairing_code() -> str:
    """Return an 8-character code using an unambiguous alphabet."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(8))


def code_hash(code: str) -> str:
    """Return the sha256 hex digest of the code (matches pairing_store)."""
    return hashlib.sha256(code.encode()).hexdigest()


def sign_request_headers(
    key: bytes,
    name: str,
    method: str,
    path: str,
    body: bytes,
) -> dict:
    """Return the three HMAC auth headers for a worker request.

    Signing string: f"{timestamp}.{METHOD}.{path}.{sha256(body).hexdigest()}"
    """
    ts = str(int(time.time()))
    body_hash = hashlib.sha256(body).hexdigest()
    message = f"{ts}.{method.upper()}.{path}.{body_hash}".encode()
    sig = hmac.new(key, message, hashlib.sha256).hexdigest()
    return {
        "X-TAOS-Worker-Name": name,
        "X-TAOS-Timestamp": ts,
        "X-TAOS-Signature": sig,
    }


def _describe_error(resp) -> str:
    """Best-effort error detail that tolerates non-JSON bodies.

    A reverse proxy or gateway in front of the controller can return plain
    text or HTML, so resp.json() would raise and mask the real status.
    """
    try:
        return str(resp.json())
    except Exception:  # noqa: BLE001
        return resp.text


async def verify_controller_proof(
    client,
    controller_url: str,
    expected_fingerprint: str,
    *,
    nonce: str | None = None,
) -> bool:
    """Verify the controller at ``controller_url`` holds the hub key
    whose fingerprint is ``expected_fingerprint``.

    Challenges the controller's pairing identity-proof endpoint with a
    random nonce and checks the reply: the returned signing public key
    must hash to ``expected_fingerprint`` (the fingerprint the mDNS
    TXT record advertised) and its signature over the nonce must
    verify. Any failure -- unreachable, no proof endpoint, malformed
    reply, wrong key, bad signature -- returns False (fail closed): a
    controller discovered over unauthenticated mDNS that cannot prove
    its advertised identity is treated as an impostor.
    """
    nonce = nonce or secrets.token_hex(32)
    try:
        resp = await client.post(
            f"{controller_url.rstrip('/')}/api/cluster/pairing/identity-proof",
            json={"nonce": nonce},
        )
    except Exception:  # noqa: BLE001 -- any transport failure is a refusal
        return False
    if getattr(resp, "status_code", None) != 200:
        return False
    try:
        data = resp.json()
    except Exception:  # noqa: BLE001 -- a malformed reply is a refusal
        return False
    got = controller_proof_fingerprint(data, nonce)
    return got is not None and hmac.compare_digest(got, expected_fingerprint)


def controller_proof_fingerprint(data, nonce: str) -> str | None:
    """Pure check of a controller identity proof over ``nonce``.

    Returns the fingerprint of the key that signed it, computed from the
    public key (never taken from the reply's ``fingerprint`` field), or None
    when the reply is malformed or the signature does not verify. Shared by
    the HTTP pairing check and the worker link's in-session proof.
    """
    from tinyagentos.hub.identity import (
        fingerprint,
        pairing_proof_message,
        verify_signature,
    )

    try:
        signing_pubkey = data["signing_pubkey"]
        signature = data["signature"]
        got = fingerprint(signing_pubkey)
    except Exception:  # noqa: BLE001 -- a malformed reply is a refusal
        return None
    if not verify_signature(signing_pubkey, pairing_proof_message(nonce), signature):
        return None
    return got


async def pin_controller_after_pairing(client, controller_url: str, state_dir: Path) -> str | None:
    """Pin the controller's hub fingerprint right after a pairing claim.

    The pairing code and the owner's approval just established trust in the
    controller at ``controller_url``; its identity proof names the hub key the
    worker link must see from now on (worker/link_pin.py). A controller too
    old to answer leaves the worker unpinned; its first verified link then
    pins once, as a logged migration.
    """
    from tinyagentos.worker.link_pin import save_pin

    nonce = secrets.token_hex(32)
    try:
        resp = await client.post(
            f"{controller_url.rstrip('/')}/api/cluster/pairing/identity-proof",
            json={"nonce": nonce},
        )
        fp = controller_proof_fingerprint(resp.json(), nonce) if resp.status_code == 200 else None
    except Exception as exc:  # noqa: BLE001 -- an old controller: pin on the first link instead
        logger.warning("controller not pinned at pairing: %s", exc)
        return None
    if fp is not None:
        save_pin(state_dir, fp)
    else:
        logger.warning("controller not pinned at pairing: it gave no valid identity proof")
    return fp


async def run_pairing(
    client,
    controller_url: str,
    name: str,
    url: str,
    platform: str,
    state_dir: Path,
    *,
    poll_interval: float = 3.0,
    timeout: float = 600.0,
    print_fn=print,
) -> bytes:
    """Drive the full pairing flow and return the signing key.

    If a key already exists in state_dir, returns it immediately (idempotent).

    Raises TimeoutError if the admin does not confirm within timeout seconds.
    Raises RuntimeError on a 404 (invalidated/unknown worker).
    """
    existing = load_signing_key(state_dir)
    if existing is not None:
        return existing

    deadline = time.monotonic() + timeout
    controller_url = controller_url.rstrip("/")

    code = generate_pairing_code()
    await _announce(client, controller_url, name, url, platform, code, print_fn)

    while True:
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"pairing timed out after {timeout}s; "
                f"re-run `python -m tinyagentos.worker.pair {controller_url} --name {name}` to resume"
            )
        await asyncio.sleep(poll_interval)

        resp = await client.post(
            f"{controller_url}/api/cluster/pairing/claim",
            json={"name": name, "code": code},
        )
        if resp.status_code == 202:
            # Not confirmed yet; keep polling.
            continue
        if resp.status_code == 410:
            # Expired; re-announce with a fresh code.
            code = generate_pairing_code()
            await _announce(client, controller_url, name, url, platform, code, print_fn)
            continue
        if resp.status_code == 200:
            key = bytes.fromhex(resp.json()["signing_key"])
            await asyncio.to_thread(save_signing_key, state_dir, key)
            await pin_controller_after_pairing(client, controller_url, state_dir)
            return key
        # 404 or any other error
        raise RuntimeError(
            f"pairing claim failed with HTTP {resp.status_code}: {_describe_error(resp)}"
        )


async def run_manual_pairing(
    client,
    controller_url: str,
    name: str,
    url: str,
    state_dir: Path,
    *,
    poll_interval: float = 3.0,
    timeout: float = 600.0,
    print_fn=print,
    force_new: bool = False,
) -> bytes:
    """Drive the free-tier manual pairing flow and return the signing key.

    Unlike run_pairing, the worker does NOT announce itself: there is no
    network discovery on the free tier. The worker shows its LAN address and
    a PIN, the user types both into taOS > Cluster > Add worker, and the
    worker polls manual-claim until the admin authorisation lands.

    If a key already exists in state_dir, returns it immediately (idempotent).
    Raises TimeoutError if the admin does not authorise within timeout seconds.
    When *force_new* is true, keep the existing key on disk until a new one is
    claimed successfully (used for refused-key re-pairing).
    """
    existing = load_signing_key(state_dir)
    if existing is not None and not force_new:
        return existing

    controller_url = controller_url.rstrip("/")
    code = generate_pairing_code()
    _print_manual_instructions(url, code, print_fn)

    deadline = time.monotonic() + timeout
    while True:
        if time.monotonic() >= deadline:
            # The refused key is still there, so the plain pairing program would
            # call this machine paired: only --pair-only asks the hub first.
            again = (f"python -m tinyagentos.worker {controller_url} --name {name} --pair-only"
                     if force_new else
                     f"python -m tinyagentos.worker.pair {controller_url} --name {name} --manual")
            raise TimeoutError(f"manual pairing timed out after {timeout}s; re-run `{again}` to resume")
        await asyncio.sleep(poll_interval)

        resp = await client.post(
            f"{controller_url}/api/cluster/pairing/manual-claim",
            json={"name": name, "code": code},
        )
        if resp.status_code == 202:
            # Admin has not entered the IP + PIN yet; keep polling.
            continue
        if resp.status_code == 200:
            key = bytes.fromhex(resp.json()["signing_key"])
            await asyncio.to_thread(save_signing_key, state_dir, key)
            await pin_controller_after_pairing(client, controller_url, state_dir)
            return key
        raise RuntimeError(
            f"manual pairing claim failed with HTTP {resp.status_code}: "
            f"{_describe_error(resp)}"
        )


def _print_manual_instructions(url: str, code: str, print_fn) -> None:
    print_fn("")
    print_fn("=" * 56)
    print_fn("  Add this worker from taOS > Cluster > Add worker:")
    print_fn(f"    Worker address : {url}")
    print_fn(f"    Pairing PIN    : {code}")
    print_fn("  Enter both, then this worker joins automatically.")
    print_fn("=" * 56)
    print_fn("")
    # Flush so the PIN reaches the terminal (or a redirected file / pipe) BEFORE
    # the poll loop blocks waiting for the admin. Without this, a non-tty run
    # (file / pipe / ssh without a tty) keeps the PIN in Python's stdio buffer
    # and the admin never sees it (fix round item F3).
    try:
        if hasattr(print_fn, "flush"):
            print_fn.flush()
        else:
            import sys

            sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- a flush failure must not break pairing
        pass


async def _announce(
    client,
    controller_url: str,
    name: str,
    url: str,
    platform: str,
    code: str,
    print_fn,
) -> None:
    resp = await client.post(
        f"{controller_url}/api/cluster/pairing/announce",
        json={
            "name": name,
            "url": url,
            "platform": platform,
            "code_hash": code_hash(code),
        },
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"announce failed with HTTP {resp.status_code}: {_describe_error(resp)}"
        )
    # Print the code prominently so the user can enter it in the taOS UI.
    # Show the literal code with no separator: the controller hashes the
    # exact string the admin types, so a cosmetic dash would make the
    # entered code mismatch the announced hash and the confirm would fail.
    print_fn("")
    print_fn("=" * 56)
    print_fn(f"  Pairing code: {code}")
    print_fn("  Enter this in taOS > Cluster to approve this worker")
    print_fn("=" * 56)
    print_fn("")
