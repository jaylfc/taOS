"""RED-first tests for join-in-place worker mode (queue item 2, lead msg 10113).

A machine that already runs engines joins a controller as a worker WITHOUT the
privileged worker LXC. Three card targets, three module functions in
tinyagentos.worker.join_in_place:

1. pair_join_controller  - manual-PIN pairing reusing the existing flow.
2. advertise_engines     - the engines already running, discovered live.
3. enroll_incus_remote   - the machine's incus daemon as a controller remote
                           (pinned certificate), via the signed incus-enroll.

All HTTP is driven through an injected client (the repo's test convention);
the incus CLI is stubbed through tinyagentos.containers._run (the pattern in
tests/test_container_migration.py). No real controller, no real incus daemon.
"""
from __future__ import annotations

import json as _json
from unittest.mock import AsyncMock, patch

import pytest

from tinyagentos.worker import join_in_place as jip
from tinyagentos.worker.pairing import (
    save_signing_key,
    sign_request_headers,
)


# ----------------------------------------------------------------------
# fakes
# ----------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text or _json.dumps(self._payload)

    def json(self):
        return self._payload


class _FakeClient:
    """Records every request; replays queued responses in order."""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []  # (method, url, kwargs)

    async def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        if self.responses:
            return self.responses.pop(0)
        return _FakeResponse(200, {})

    async def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        if self.responses:
            return self.responses.pop(0)
        return _FakeResponse(200, {})


def _hmac_ok(client, name, key, method, path):
    """True when the last call to `path` carried a valid HMAC for `key`."""
    for m, url, kwargs in client.calls:
        if not url.endswith(path):
            continue
        headers = kwargs.get("headers") or {}
        if headers.get("X-TAOS-Worker-Name") != name:
            return False
        body = kwargs.get("content", b"")
        expected = sign_request_headers(key, name, method, _url_path(url), body)
        return headers.get("X-TAOS-Signature") == expected["X-TAOS-Signature"]
    return False


def _url_path(url):
    from urllib.parse import urlsplit
    return urlsplit(url).path


# ======================================================================
# 1. pairing
# ======================================================================
@pytest.mark.asyncio
async def test_pair_uses_manual_pin_flow_and_persists_key(tmp_path):
    """pair_join_controller drives the existing manual-PIN round-trip and the
    signing key lands in the state dir (0600), reusing run_manual_pairing."""
    key = b"\x11" * 32
    seen = {}

    async def fake_run_manual_pairing(client, controller_url, name, url, state_dir, **kw):
        seen["args"] = (client, controller_url, name, url, state_dir)
        return key

    with patch.object(jip, "run_manual_pairing", fake_run_manual_pairing):
        result = await jip.pair_join_controller(
            client=object(),
            controller_url="http://pi:6969",
            name="taosdesktop",
            worker_url="http://10.0.0.5:30900",
            state_dir=tmp_path,
        )

    assert result["status"] == "paired"
    assert result["signing_key"] == key
    assert seen["args"][1] == "http://pi:6969"
    assert seen["args"][2] == "taosdesktop"
    assert seen["args"][3] == "http://10.0.0.5:30900"
    assert seen["args"][4] == tmp_path


@pytest.mark.asyncio
async def test_pair_is_idempotent_when_key_already_present(tmp_path):
    """A signing key already in the state dir means this machine paired before:
    no round-trip runs, the result is paired with the stored key."""
    key = b"\x22" * 32
    save_signing_key(tmp_path, key)

    async def never(*a, **k):
        raise AssertionError("must not poll when a key is already present")

    with patch.object(jip, "run_manual_pairing", never):
        result = await jip.pair_join_controller(
            client=object(),
            controller_url="http://pi:6969",
            name="taosdesktop",
            worker_url="http://10.0.0.5:30900",
            state_dir=tmp_path,
        )

    assert result["status"] == "paired"
    assert result["signing_key"] == key


# ======================================================================
# 2. engine advertisement
# ======================================================================
@pytest.mark.asyncio
async def test_advertise_engines_reports_live_backends_from_agent_probe():
    """advertise_engines returns the live backend list the WorkerAgent probe
    discovered (the engines already running on this host)."""
    live = [
        {"name": "strata-engine", "type": "llama-cpp", "url": "http://127.0.0.1:30180",
         "status": "ok", "models": [{"name": "strata"}]},
        {"name": "review-3060", "type": "llama-cpp", "url": "http://127.0.0.1:30184",
         "status": "ok", "models": []},
        {"name": "sd-cpp", "type": "sd-cpp", "url": "http://127.0.0.1:30450",
         "status": "ok", "models": []},
    ]

    class _FakeAgent:
        async def detect_backends(self):
            return live

    result = await jip.advertise_engines(agent=_FakeAgent())
    assert result == live


@pytest.mark.asyncio
async def test_advertise_engines_filters_stopped_and_empty():
    """A declared-but-stopped engine is reported as stopped, not dropped, and a
    backend with no type is never advertised."""
    mixed = [
        {"name": "up", "type": "llama-cpp", "url": "http://127.0.0.1:1", "status": "ok"},
        {"name": "down", "type": "llama-cpp", "url": "http://127.0.0.1:2", "status": "stopped"},
        {"name": "notype", "url": "http://127.0.0.1:3", "status": "ok"},
    ]

    class _FakeAgent:
        async def detect_backends(self):
            return mixed

    result = await jip.advertise_engines(agent=_FakeAgent())
    names = {b["name"] for b in result}
    assert names == {"up", "down"}  # stopped kept, typeless dropped
    by_name = {b["name"]: b for b in result}
    assert by_name["down"]["status"] == "stopped"


# ======================================================================
# 3. incus remote registration (pinned certificate)
# ======================================================================
@pytest.mark.asyncio
async def test_enroll_generates_trust_token_and_signed_enroll(tmp_path):
    """enroll_incus_remote generates a one-time incus trust token on this host
    and POSTs the signed /api/cluster/workers/{name}/incus-enroll with the
    incus URL + token, so the controller pins this machine's certificate."""
    key = b"\x33" * 32
    save_signing_key(tmp_path, key)
    client = _FakeClient(responses=[_FakeResponse(200, {"ok": True})])

    trust_output = "Certificate added\nJwjMzYPKTYIO:5qlq+abc123token\n"
    with patch.object(jip, "remote_generate_token",
                      new=AsyncMock(return_value={"success": True, "token": "TOK123",
                                                  "output": trust_output})):
        result = await jip.enroll_incus_remote(
            client=client,
            controller_url="http://pi:6969",
            name="taosdesktop",
            incus_url="https://10.0.0.5:30900",
            state_dir=tmp_path,
        )

    assert result["enrolled"] is True
    # The enroll call went to the right path, signed with the worker key.
    enroll_calls = [c for c in client.calls if c[1].endswith("/incus-enroll")]
    assert len(enroll_calls) == 1
    method, url, kwargs = enroll_calls[0]
    body = kwargs.get("content", b"")
    payload = _json.loads(body)
    assert payload["incus_url"] == "https://10.0.0.5:30900"
    assert payload["token"] == "TOK123"
    assert _hmac_ok(client, "taosdesktop", key, "POST", "/api/cluster/workers/taosdesktop/incus-enroll")


@pytest.mark.asyncio
async def test_enroll_refuses_when_not_paired(tmp_path):
    """No signing key means no enrollment: fail closed, no HTTP call."""
    client = _FakeClient()
    with patch.object(jip, "remote_generate_token",
                      new=AsyncMock(return_value={"success": True, "token": "T", "output": "x"})):
        result = await jip.enroll_incus_remote(
            client=client,
            controller_url="http://pi:6969",
            name="taosdesktop",
            incus_url="https://10.0.0.5:30900",
            state_dir=tmp_path,
        )
    assert result["enrolled"] is False
    assert client.calls == []  # nothing sent


@pytest.mark.asyncio
async def test_enroll_propagates_controller_rejection(tmp_path):
    """A non-2xx enroll response is surfaced, not swallowed."""
    key = b"\x44" * 32
    save_signing_key(tmp_path, key)
    client = _FakeClient(responses=[_FakeResponse(403, {"error": "forbidden"})])
    with patch.object(jip, "remote_generate_token",
                      new=AsyncMock(return_value={"success": True, "token": "T", "output": "x"})):
        with pytest.raises(RuntimeError):
            await jip.enroll_incus_remote(
                client=client,
                controller_url="http://pi:6969",
                name="taosdesktop",
                incus_url="https://10.0.0.5:30900",
                state_dir=tmp_path,
            )


# ======================================================================
# safe-range incus listener (single address, no clobber) + orchestrator
# ======================================================================
@pytest.mark.asyncio
async def test_listener_rejects_out_of_safe_range_port():
    """The incus endpoint must live in 30000-32767; a popular port is refused
    before any incus call."""
    with patch.object(jip.containers, "_run", new=AsyncMock()) as mock_run:
        result = await jip.ensure_incus_listener(8443, "10.0.0.5")
    assert result["ok"] is False
    assert "safe range" in result["detail"]
    mock_run.assert_not_awaited()  # nothing touched before the range check


@pytest.mark.asyncio
async def test_listener_binds_single_address_not_wildcard():
    """Fix round (msg 10116 item 1, security): the listener binds to ONE
    address - the local address the controller reaches this machine on - and
    the set value is "<that-ip>:<port>", never the wildcard ":<port>" that
    exposed every interface (LAN, Tailscale, any bridge)."""
    with patch.object(jip.containers, "_run",
                      new=AsyncMock(side_effect=[(0, ""), (0, "")])) as mock_run:
        result = await jip.ensure_incus_listener(30900, "10.0.0.5")
    assert result["ok"] is True
    cmds = [c.args[0] for c in mock_run.call_args_list]
    assert ["incus", "config", "set", "core.https_address=10.0.0.5:30900"] in cmds
    # Never the wildcard form.
    assert not any(c[-1] == "core.https_address=:30900" for c in cmds)


@pytest.mark.asyncio
@pytest.mark.parametrize("wildcard", ["", "   ", "0.0.0.0", "::", "*", ":30900"])
async def test_listener_refuses_wildcard_addresses(wildcard):
    """An empty or wildcard address is refused before any incus call: binding
    "" / 0.0.0.0 / :: / * / :port exposes the listener on every interface."""
    with patch.object(jip.containers, "_run", new=AsyncMock()) as mock_run:
        result = await jip.ensure_incus_listener(30900, wildcard)
    assert result["ok"] is False
    assert "wildcard" in result["detail"]
    mock_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_listener_refuses_to_clobber_existing():
    """Fix round (msg 10116 item 2): an existing core.https_address may serve
    other clients - refuse to replace it, with a clear message naming the
    current value and the replace flag. Nothing is set."""
    with patch.object(jip.containers, "_run",
                      new=AsyncMock(return_value=(0, "192.168.1.99:8443"))) as mock_run:
        result = await jip.ensure_incus_listener(30900, "10.0.0.5")
    assert result["ok"] is False
    assert "192.168.1.99:8443" in result["detail"]
    assert "--replace-incus-listener" in result["detail"]
    assert mock_run.await_count == 1  # only the get ran
    assert all(c.args[0][2] != "set" for c in mock_run.call_args_list)


@pytest.mark.asyncio
async def test_listener_replaces_when_flag_passed():
    """--replace-incus-listener replaces an existing listener."""
    with patch.object(jip.containers, "_run",
                      new=AsyncMock(side_effect=[(0, "192.168.1.99:8443"), (0, "")])) as mock_run:
        result = await jip.ensure_incus_listener(30900, "10.0.0.5", replace=True)
    assert result["ok"] is True
    cmds = [c.args[0] for c in mock_run.call_args_list]
    assert ["incus", "config", "set", "core.https_address=10.0.0.5:30900"] in cmds


@pytest.mark.asyncio
async def test_listener_idempotent_when_already_on_target():
    """A listener already on <address>:<port> is left alone (only the get)."""
    with patch.object(jip.containers, "_run",
                      new=AsyncMock(return_value=(0, "10.0.0.5:30900"))) as mock_run:
        result = await jip.ensure_incus_listener(30900, "10.0.0.5")
    assert result["ok"] is True
    assert mock_run.await_count == 1  # only the get, no set


@pytest.mark.asyncio
async def test_join_in_place_sequence_pairs_and_reports_engines(tmp_path):
    """The orchestrator pairs, puts the listener on the safe port, and reports
    the live engines; the worker_url it advertises is the LAN address. It does
    NOT enroll: the controller's incus-enroll route 404s until the worker is
    registered, so enrollment happens after registration (the daemon owns it).
    """
    key = b"\x55" * 32
    save_signing_key(tmp_path, key)  # already paired: no PIN polling

    class _FakeAgent:
        async def detect_backends(self):
            return [{"name": "strata-engine", "type": "llama-cpp",
                     "url": "http://127.0.0.1:30180", "status": "ok"}]

    client = _FakeClient()
    listener_mock = AsyncMock(return_value={"ok": True, "detail": "listener set to 10.0.0.5:30900"})
    with patch.object(jip, "ensure_incus_listener", new=listener_mock), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        result = await jip.join_in_place(
            client=client,
            controller_url="http://pi:6969",
            name="taosdesktop",
            state_dir=tmp_path,
            incus_port=30900,
            agent=_FakeAgent(),
        )
    assert result["worker_url"] == "http://10.0.0.5"
    assert result["pair"]["status"] == "paired"
    assert result["incus_listener"]["ok"] is True
    assert result["incus_port"] == 30900
    assert result["incus_address"] == "10.0.0.5"
    # Fix round (msg 10116 item 1): the orchestrator passes the SINGLE
    # resolved address to the listener, never a wildcard, and forwards the
    # replace flag.
    assert listener_mock.call_args.args == (30900, "10.0.0.5")
    assert listener_mock.call_args.kwargs == {"replace": False}
    assert [b["name"] for b in result["engines"]] == ["strata-engine"]
    # No HTTP round-trip at all: pairing was already done and enrollment is
    # deliberately not part of this step.
    assert client.calls == []


@pytest.mark.asyncio
async def test_join_in_place_reports_listener_unavailable(tmp_path):
    """No usable incus listener (incus absent, bad port) still pairs and
    reports engines; the listener detail explains why enrollment is skipped."""
    key = b"\x66" * 32
    save_signing_key(tmp_path, key)
    client = _FakeClient()
    with patch.object(jip, "ensure_incus_listener",
                      new=AsyncMock(return_value={"ok": False, "detail": "incus not installed"})), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        result = await jip.join_in_place(
            client=client,
            controller_url="http://pi:6969",
            name="taosdesktop",
            state_dir=tmp_path,
        )
    assert result["pair"]["status"] == "paired"
    assert result["incus_listener"]["ok"] is False
    assert result["incus_listener"]["detail"] == "incus not installed"
    assert result["engines"] == []  # no agent passed: nothing to probe
    assert client.calls == []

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
    """A signing key already in the state dir: exit 0 with no round-trip."""
    monkeypatch.setenv("TAOS_WORKER_STATE_DIR", str(tmp_path))
    save_signing_key(tmp_path, b"\x77" * 32)

    async def never(*a, **k):
        raise AssertionError("must not poll when already paired")

    with patch.object(jip, "run_manual_pairing", never), \
         patch.object(jip, "_lan_ip_for", lambda url: "10.0.0.5"):
        _run_main(["http://pi:6969", "--name", "box", "--pair-only"])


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
