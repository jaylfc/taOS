"""RED tests for the first-run join pairing round-trip (item 4, lead msg 10077).

Authoritative scope (msg 10052 item 4 + msg 10077): "Do the real pairing with
the existing cluster pairing (manual PIN: this machine shows a PIN, the
controller owner approves), so a joined machine is actually registered."

The controller-side manual pairing machinery (ClusterPairingStore
.manual_authorize / manual_claim, the signing key) is complete and tested in
test_routes_cluster_pairing.py. What was missing: the first-run join route only
probed TCP reachability, so a "joined" machine was never registered. The manual
flow is the one the controller's desktop UI (Cluster > Add worker) completes
end to end: this machine shows its pairing code + address, the owner types both
into taOS > Cluster > Add worker, and this machine polls manual-claim until the
authorisation lands, claims its signing key, and registers itself.

tinyagentos.first_run_join drives the joining machine's side:
  claim_join_pairing  (poll manual-claim; claim the key on approval)
  register_join_worker (signed POST /api/cluster/workers)

These tests are written RED-first: tinyagentos.first_run_join did not exist
when this file was first run (the collection-error RED the workflow names for
new-module cards).
"""
from __future__ import annotations

import json as _json
from unittest.mock import AsyncMock, MagicMock

import pytest


def _resp(status_code=200, payload=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = payload if payload is not None else {}
    return resp


def _client(*responses):
    """An httpx-shaped async client whose .post returns queued responses."""
    client = MagicMock()
    client.post = AsyncMock(side_effect=list(responses))
    return client


# ----------------------------------------------------------------------
# claim_join_pairing
# ----------------------------------------------------------------------

class TestClaimJoinPairing:
    @pytest.mark.asyncio
    async def test_awaiting_approval_on_202(self, tmp_path):
        from tinyagentos import first_run_join

        client = _client(_resp(202, {"status": "awaiting"}))
        out = await first_run_join.claim_join_pairing(
            client, "http://ctrl:30001", "laptop", "ABCD2345", tmp_path
        )
        assert out == {"status": "awaiting_approval"}
        # the poll went to the manual-claim endpoint
        assert client.post.call_args[0][0] == (
            "http://ctrl:30001/api/cluster/pairing/manual-claim"
        )
        body = client.post.call_args[1]["json"]
        assert body == {"name": "laptop", "code": "ABCD2345"}

    @pytest.mark.asyncio
    async def test_paired_on_200_saves_the_key(self, tmp_path):
        from tinyagentos import first_run_join

        key = b"\xaa" * 32
        client = _client(_resp(200, {"signing_key": key.hex(), "url": "http://w"}))
        out = await first_run_join.claim_join_pairing(
            client, "http://ctrl:30001", "laptop", "ABCD2345", tmp_path
        )
        assert out["status"] == "paired"
        assert out["signing_key"] == key
        # the signing key landed in the worker state dir (the worker agent
        # authenticates with it after first boot)
        assert (tmp_path / "signing_key").read_bytes() == key

    @pytest.mark.asyncio
    async def test_strips_trailing_slash(self, tmp_path):
        from tinyagentos import first_run_join

        client = _client(_resp(202))
        await first_run_join.claim_join_pairing(
            client, "http://ctrl:30001/", "w", "CODE1234", tmp_path
        )
        url = client.post.call_args[0][0]
        assert url == "http://ctrl:30001/api/cluster/pairing/manual-claim"
        assert "//api" not in url

    @pytest.mark.asyncio
    async def test_raises_on_unexpected_status(self, tmp_path):
        from tinyagentos import first_run_join

        client = _client(_resp(429, text="too many pairing attempts"))
        with pytest.raises(RuntimeError, match="manual-claim"):
            await first_run_join.claim_join_pairing(
                client, "http://ctrl:30001", "w", "CODE1234", tmp_path
            )

    @pytest.mark.asyncio
    async def test_idempotent_when_key_already_saved(self, tmp_path):
        # a key already in the state dir means this machine paired before:
        # no manual-claim poll, just report paired.
        from tinyagentos import first_run_join

        key = b"\xdd" * 32
        (tmp_path / "signing_key").write_bytes(key)
        client = _client()  # no responses queued: any call would fail
        out = await first_run_join.claim_join_pairing(
            client, "http://ctrl:30001", "laptop", "ABCD2345", tmp_path
        )
        assert out["status"] == "paired"
        assert out["signing_key"] == key
        assert client.post.await_count == 0


# ----------------------------------------------------------------------
# register_join_worker
# ----------------------------------------------------------------------

class TestRegisterJoinWorker:
    @pytest.mark.asyncio
    async def test_registers_with_hmac_headers(self):
        from tinyagentos import first_run_join

        client = _client(_resp(200, {"status": "registered"}))
        key = b"\x01" * 32
        await first_run_join.register_join_worker(
            client, "http://ctrl:30001", "laptop", "http://192.168.1.50",
            "linux", key,
        )
        client.post.assert_awaited_once()
        call = client.post.call_args
        assert call[0][0] == "http://ctrl:30001/api/cluster/workers"
        headers = call[1]["headers"]
        assert headers["X-TAOS-Worker-Name"] == "laptop"
        assert "X-TAOS-Timestamp" in headers
        assert "X-TAOS-Signature" in headers
        assert headers["content-type"] == "application/json"

    @pytest.mark.asyncio
    async def test_sends_the_worker_identity_body(self):
        from tinyagentos import first_run_join

        client = _client(_resp(200))
        await first_run_join.register_join_worker(
            client, "http://ctrl:30001", "laptop", "http://192.168.1.50",
            "linux", b"\x02" * 32,
        )
        body = _json.loads(client.post.call_args[1]["content"])
        assert body["name"] == "laptop"
        assert body["url"] == "http://192.168.1.50"
        assert body["platform"] == "linux"
        assert body["hardware"] == {}
        assert body["backends"] == []

    @pytest.mark.asyncio
    async def test_409_already_registered_counts_as_success(self):
        from tinyagentos import first_run_join

        client = _client(_resp(409, {"error": "already registered"}))
        # must not raise: the machine is registered either way
        await first_run_join.register_join_worker(
            client, "http://ctrl:30001", "laptop", "http://w:1", "linux",
            b"\x03" * 32,
        )

    @pytest.mark.asyncio
    async def test_raises_on_server_error(self):
        from tinyagentos import first_run_join

        client = _client(_resp(500, text="internal error"))
        with pytest.raises(RuntimeError, match="register"):
            await first_run_join.register_join_worker(
                client, "http://ctrl:30001", "laptop", "http://w:1", "linux",
                b"\x04" * 32,
            )