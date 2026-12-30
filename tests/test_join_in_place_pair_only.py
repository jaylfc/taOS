"""--pair-only / --no-incus-enroll CLI flow (tsk-4dfk6e).

Split out of tests/test_join_in_place.py by concern (the 500-line file-size
cap): this file drives the worker CLI's --pair-only path and the PIN flush,
while the main join file covers the join sequence, engine advertising, incus
enrollment and the safe-range listener.
"""

from __future__ import annotations

import json

import httpx

from unittest.mock import AsyncMock, patch

import pytest

from tinyagentos.worker import join_in_place as jip
from tinyagentos.worker.pairing import save_signing_key
from tinyagentos.worker.node_signin import RELEASE_PATH


# ======================================================================
# tsk-4dfk6e: --pair-only and --no-incus-enroll
# ======================================================================
def _run_main(argv):
    import sys
    from tinyagentos.worker import __main__ as wmain

    with patch.object(sys, "argv", ["tinyagentos.worker", *argv]):
        wmain.main()


def test_pair_only_pairs_then_exits_without_registering(tmp_path, monkeypatch):
    """--pair-only runs only pair_join_controller with the given state dir:
    no agent, no registration, no incus, no daemon."""
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    pair = AsyncMock(return_value={"status": "paired", "signing_key": b"k"})
    daemon = AsyncMock()

    class _NoAgent:
        def __init__(self, *a, **k):
            raise AssertionError("--pair-only must not build a WorkerAgent")

    with patch.object(jip, "pair_join_controller", pair), \
         patch.object(jip, "run_join_in_place_daemon", daemon), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"), \
         patch("tinyagentos.worker.agent.WorkerAgent", _NoAgent):
        _run_main(["http://pi:6969", "--name", "box", "--pair-only"])

    assert pair.await_count == 1
    assert pair.call_args.args[1:3] == ("http://pi:6969", "box")
    assert pair.call_args.args[4] == tmp_path
    daemon.assert_not_called()


def test_pair_only_already_paired_exits_at_once(tmp_path, monkeypatch):
    """A signing key already in the state dir: one probe, accepted -> exit 0, no pairing."""
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    save_signing_key(tmp_path, b"\x77" * 32)

    async def never(*a, **k):
        raise AssertionError("must not poll when already paired")

    fake = _FakeClient(lambda url, content, headers: _Resp(200, {"ok": True, "released": 0}))
    with patch.object(jip, "run_manual_pairing", never), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"), \
         patch("httpx.AsyncClient", return_value=fake):
        _run_main(["http://pi:6969", "--name", "box", "--pair-only"])
    assert len(fake.calls) == 1
    assert fake.calls[0]["url"].endswith(RELEASE_PATH)


@pytest.mark.asyncio
async def test_no_incus_enroll_skips_listener_and_enroll(tmp_path):
    """enroll_incus=False: pairs, registers, advertises, but never touches the
    incus listener or enroll_incus_remote; the skip is logged."""
    save_signing_key(tmp_path, b"\x88" * 32)
    events = []

    class _Agent:
        def __init__(self, *a, **k):
            pass

        async def register(self):
            events.append("register")
            return True

        async def detect_backends(self):
            return []

        async def run(self):
            events.append("run")

    listener = AsyncMock()
    enroll = AsyncMock()
    with patch("tinyagentos.worker.agent.WorkerAgent", _Agent), \
         patch.object(jip, "ensure_incus_listener", listener), \
         patch.object(jip, "enroll_incus_remote", enroll), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        await jip.run_join_in_place_daemon(
            "http://pi:6969", "box", tmp_path, enroll_incus=False,
        )
    assert events == ["register", "run"]
    listener.assert_not_called()
    enroll.assert_not_called()


def test_cli_passes_no_incus_enroll_through():
    daemon = AsyncMock()
    with patch.object(jip, "run_join_in_place_daemon", daemon):
        _run_main(["http://pi:6969", "--join-in-place", "--no-incus-enroll"])
    assert daemon.call_args.kwargs["enroll_incus"] is False


@pytest.mark.asyncio
async def test_pair_only_flushes_pin_before_waiting(tmp_path, monkeypatch, capsys):
    """(F3) The PIN must reach stdout (a redirected file / pipe / ssh-no-tty)
    BEFORE run_manual_pairing blocks polling for the admin. run_pair_only
    flushes stdout after pairing so the output is not stranded in the buffer."""
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    flushed = {"count": 0}

    class _CountingStdout:
        def __init__(self, inner):
            self._inner = inner

        def write(self, s):
            return self._inner.write(s)

        def flush(self):
            flushed["count"] += 1

        def __getattr__(self, name):
            return getattr(self._inner, name)

    import sys

    async def fake_pair(client, controller_url, name, url, state_dir, **kw):
        # The PIN is printed by the real flow; here we just confirm the
        # surrounding run_pair_only flushes before returning.
        print("    Pairing PIN    : 123456")
        return {"status": "paired", "signing_key": b"k"}

    monkeypatch.setattr(sys, "stdout", _CountingStdout(sys.stdout))
    with patch.object(jip, "pair_join_controller", fake_pair), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        await jip.run_pair_only("http://pi:6969", "box", tmp_path)

    captured = capsys.readouterr()
    assert "Pairing PIN" in captured.out
    assert flushed["count"] >= 1


def test_manual_pairing_flushes_after_printing_pin(tmp_path):
    """(F3) _print_manual_instructions flushes so the PIN is not stranded in
    the stdio buffer when the process has no tty."""
    from tinyagentos.worker import pairing as pairing_mod

    flushed = {"count": 0}

    class _CountingPrint:
        def __call__(self, *a, **k):
            pass

        def flush(self):
            flushed["count"] += 1

    # print_fn is a bound-ish callable with a flush attribute; the production
    # code flushes print_fn's owner when it has one, else sys.stdout.
    cp = _CountingPrint()
    pairing_mod._print_manual_instructions("http://10.0.0.5:30900", "123456", cp)
    assert flushed["count"] >= 1


def test_pair_only_real_run_with_key_makes_no_http_call_and_no_pin(tmp_path, monkeypatch, capsys):
    """(8) Lead round-2 item: run the REAL run_pair_only with a signing key
    already in the state dir. pair_join_controller returns at once on an
    existing key, so there must be NO HTTP call and NO PIN printed."""
    import httpx

    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    save_signing_key(tmp_path, b"\x77" * 32)

    calls = []

    class _SpyTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            calls.append(str(request.url))
            raise AssertionError(f"no HTTP call expected, got {request.url}")

    real_client = httpx.AsyncClient

    def _spy_client(*a, **k):
        k["transport"] = _SpyTransport()
        return real_client(*a, **k)

    monkeypatch.setattr(httpx, "AsyncClient", _spy_client)

    async def no_pair(*a, **k):
        raise AssertionError("run_manual_pairing must not run when a key exists")

    monkeypatch.setattr(jip, "run_manual_pairing", no_pair)
    monkeypatch.setattr(jip, "_lan_ip_for", lambda url: "10.0.0.5")

    import asyncio
    result = asyncio.run(jip.run_pair_only("http://pi:6969", "box", tmp_path))

    assert result["status"] == "paired"
    assert calls == []
    captured = capsys.readouterr()
    # No PIN / manual-pairing instructions were printed (the key short-circuits
    # the flow before _print_manual_instructions).
    assert "PIN" not in captured.out, f"a PIN was printed:\n{captured.out}"

class _Resp:
    def __init__(self, status_code, body, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text or json.dumps(body)

    def json(self):
        return self._body


class _FakeClient:
    def __init__(self, responder):
        self._responder = responder
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, content=None, headers=None):
        self.calls.append({"url": url, "content": content, "headers": headers})
        return self._responder(url, content, headers)


@pytest.mark.asyncio
async def test_pair_only_existing_key_accepted_makes_one_probe_no_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    key = b"\x77" * 32
    save_signing_key(tmp_path, key)
    fake = _FakeClient(lambda url, content, headers: _Resp(200, {"ok": True, "released": 0}))

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", AsyncMock(side_effect=AssertionError("no pairing"))):
                result = await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)

    assert result["status"] == "paired"
    assert result["signing_key"] == key
    assert len(fake.calls) == 1
    assert fake.calls[0]["url"] == "http://pi:6969" + RELEASE_PATH
    sent = json.loads(fake.calls[0]["content"])
    assert sent["local_uid"] == 0
    assert sent["kind"] == "desktop"
    assert "nonce" in sent


@pytest.mark.asyncio
async def test_pair_only_refused_key_hub_code_field_starts_new_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    old_key = b"\x01" * 32
    new_key = b"\x02" * 32
    save_signing_key(tmp_path, old_key)
    fake = _FakeClient(lambda url, content, headers: _Resp(401, {"error": "Signature verification failed", "code": "bad_signature"}))

    async def fake_pair(client, controller_url, name, url, state_dir, **kw):
        save_signing_key(state_dir, new_key)
        return new_key

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", fake_pair):
                result = await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)

    assert result["status"] == "paired"
    assert result["signing_key"] == new_key
    assert result["repaired"] is True


@pytest.mark.asyncio
async def test_pair_only_stale_timestamp_hub_code_field_exits_no_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    old_key = b"\x01" * 32
    save_signing_key(tmp_path, old_key)
    fake = _FakeClient(lambda url, content, headers: _Resp(401, {"error": "Timestamp too far from server time", "code": "stale_timestamp"}))

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", AsyncMock(side_effect=AssertionError("no pairing"))):
                with pytest.raises(RuntimeError) as e:
                    await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)
    assert "stale_timestamp" in str(e.value) or "Timestamp" in str(e.value)
    assert (tmp_path / "signing_key").read_bytes() == old_key


@pytest.mark.asyncio
async def test_pair_only_refused_key_starts_new_pairing_and_replaces_key(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    old_key = b"\x01" * 32
    new_key = b"\x02" * 32
    save_signing_key(tmp_path, old_key)
    fake = _FakeClient(lambda url, content, headers: _Resp(401, {"error": "This worker is not paired", "code": "worker_not_paired"}))

    async def fake_pair(client, controller_url, name, url, state_dir, **kw):
        assert kw.get("force_new") is True
        # old key must still be on disk until success
        assert state_dir.joinpath("signing_key").read_bytes() == old_key
        save_signing_key(state_dir, new_key)
        return new_key

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", fake_pair):
                result = await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)

    assert result["status"] == "paired"
    assert result["signing_key"] == new_key
    assert result["repaired"] is True
    assert (tmp_path / "signing_key").read_bytes() == new_key
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_pair_only_refused_key_timeout_keeps_old_key(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    old_key = b"\x03" * 32
    save_signing_key(tmp_path, old_key)
    fake = _FakeClient(lambda url, content, headers: _Resp(401, {"error": "bad_signature"}))

    async def fake_pair(*a, **k):
        raise TimeoutError("timed out")

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", fake_pair):
                with pytest.raises(TimeoutError):
                    await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)

    assert (tmp_path / "signing_key").read_bytes() == old_key


@pytest.mark.asyncio
async def test_pair_only_hub_unreachable_exits_with_reason_no_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    old_key = b"\x04" * 32
    save_signing_key(tmp_path, old_key)

    def boom(*a, **k):
        raise httpx.ConnectError("no route")

    fake = _FakeClient(boom)

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", AsyncMock(side_effect=AssertionError("no pairing"))):
                with pytest.raises(RuntimeError) as e:
                    await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)
    assert "hub not reachable" in str(e.value)
    assert (tmp_path / "signing_key").read_bytes() == old_key


@pytest.mark.asyncio
async def test_pair_only_clock_error_exits_with_reason_no_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    old_key = b"\x05" * 32
    save_signing_key(tmp_path, old_key)
    fake = _FakeClient(lambda url, content, headers: _Resp(401, {"error": "stale_timestamp"}))

    with patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        with patch("httpx.AsyncClient", return_value=fake):
            with patch.object(jip, "run_manual_pairing", AsyncMock(side_effect=AssertionError("no pairing"))):
                with pytest.raises(RuntimeError) as e:
                    await jip.run_pair_only("http://pi:6969", "box", tmp_path, probe_existing=True)
    assert "stale_timestamp" in str(e.value).lower() or "remote_unavailable" in str(e.value).lower()
    assert (tmp_path / "signing_key").read_bytes() == old_key


@pytest.mark.asyncio
async def test_a_forced_pairing_that_runs_out_of_time_names_a_command_that_works(tmp_path):
    """``pair --manual`` would find the refused key and say "paired"."""
    from tinyagentos.worker.pairing import run_manual_pairing

    save_signing_key(tmp_path, b"\x04" * 32)

    async def text(**kw):
        with pytest.raises(TimeoutError) as err:
            await run_manual_pairing(None, "http://pi:6969/", "box", "http://10.0.0.5", tmp_path,
                                     timeout=0, print_fn=lambda *a, **k: None, **kw)
        return str(err.value)

    forced = await text(force_new=True)
    assert "tinyagentos.worker http://pi:6969 --name box --pair-only" in forced
    assert "--manual" not in forced
    (tmp_path / "signing_key").unlink()
    assert "tinyagentos.worker.pair http://pi:6969 --name box --manual" in await text()
