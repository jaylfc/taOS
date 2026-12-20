"""First-run join pairing round-trip (item 4, lead msg 10077).

Design: /var/lib/taos-quickfix/inbox/first-run-setup-20261209.md step 2b:
"this machine shows a PIN, and the controller asks its owner to approve
'Add <machine> to your taOS?' with that PIN. This uses the existing cluster
pairing (announce/claim with a code, or manual PIN). On approval, the machine
is registered as a worker."

Lead msg 10077 names this card "join PIN pairing (item 4, the controller-side
approval round-trip + signing key)" and msg 10052 item 4 pins the shape:
"manual PIN: this machine shows a PIN, the controller owner approves". This
module drives the MANUAL-PIN flow, the one the controller's desktop UI
(Cluster > Add worker, desktop/src/apps/ClusterApp.tsx) completes end to
end: this machine shows its pairing code + address, the controller owner
types both into taOS > Cluster > Add worker (POST /api/cluster/pairing/
manual), and this machine polls manual-claim until the authorisation lands.

The controller-side machinery (ClusterPairingStore.manual_authorize /
manual_claim, the signing key) is complete and tested in
tests/test_routes_cluster_pairing.py. What was missing: the first-run join
route only probed TCP reachability and ignored the pairing, so a "joined"
machine was never registered. This module drives the JOINING machine's side
of the round-trip, on the machine's behalf (agent parity: the setup routes
are what a person or an agent drives):

  this machine shows its code (the route generates + persists it)
    -> the controller owner approves it (Cluster > Add worker)
    -> manual-claim (this machine collects its signing key)
    -> signed registration (POST /api/cluster/workers, HMAC headers)

The signing key lands in the worker state dir (save_signing_key) so the
worker agent authenticates with it after first boot. The HTTP client is
injected so tests drive the round-trip without real HTTP; the calls match
the contracts pinned by tests/test_routes_cluster_pairing.py and the worker
client in tinyagentos/worker/pair.py (run_manual_pairing).
"""
from __future__ import annotations

import json as _json
from pathlib import Path

from tinyagentos.worker.pairing import (
    generate_pairing_code,
    load_signing_key,
    save_signing_key,
    sign_request_headers,
)


def _describe_error(resp) -> str:
    """Best-effort error detail that tolerates non-JSON bodies.

    A reverse proxy or gateway in front of the controller can return plain
    text or HTML, so resp.json() would raise and mask the real status.
    """
    try:
        return str(resp.json())
    except Exception:  # noqa: BLE001
        return resp.text


async def claim_join_pairing(
    client,
    controller_url: str,
    name: str,
    code: str,
    state_dir: Path,
) -> dict:
    """Poll the manual pairing once: claim the key when the owner approved.

    Returns ``{"status": "awaiting_approval"}`` while the controller owner has
    not entered this machine's code yet (manual-claim answers 202 for both
    "not authorised yet" and "no authorisation for this code" -- by design,
    so a wrong code is indistinguishable from waiting), or
    ``{"status": "paired", "signing_key": key}`` once the authorisation
    landed and the key was claimed.

    Idempotent: a signing key already in ``state_dir`` means this machine
    paired before, so no round-trip runs and the result is ``paired``.
    """
    existing = load_signing_key(state_dir)
    if existing is not None:
        return {"status": "paired", "signing_key": existing}

    controller_url = controller_url.rstrip("/")
    resp = await client.post(
        f"{controller_url}/api/cluster/pairing/manual-claim",
        json={"name": name, "code": code},
    )
    if resp.status_code == 200:
        key = bytes.fromhex(resp.json()["signing_key"])
        save_signing_key(state_dir, key)
        return {"status": "paired", "signing_key": key}
    if resp.status_code == 202:
        # The owner has not entered the code yet; the caller keeps polling.
        return {"status": "awaiting_approval"}
    raise RuntimeError(
        f"manual-claim failed with HTTP {resp.status_code}: {_describe_error(resp)}"
    )


async def register_join_worker(
    client,
    controller_url: str,
    name: str,
    worker_url: str,
    platform: str,
    key: bytes,
) -> None:
    """POST /api/cluster/workers with HMAC auth so the machine is registered.

    The signing string and headers byte-match tinyagentos.cluster.worker_auth
    (and the worker CLI's _signed_register): a 409 (already registered)
    counts as success, matching the worker CLI.
    """
    path = "/api/cluster/workers"
    payload = {
        "name": name,
        "url": worker_url,
        "platform": platform,
        "hardware": {},
        "backends": [],
        "capabilities": [],
        "models": [],
    }
    body = _json.dumps(payload).encode()
    headers = sign_request_headers(key, name, "POST", path, body)
    headers["content-type"] = "application/json"
    resp = await client.post(
        f"{controller_url}{path}",
        content=body,
        headers=headers,
    )
    if resp.status_code not in (200, 409):
        raise RuntimeError(
            f"register failed with HTTP {resp.status_code}: {_describe_error(resp)}"
        )