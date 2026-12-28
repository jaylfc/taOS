"""What the set-up command keeps follows how it knew the controller."""
from __future__ import annotations

import httpx
import pytest

from tinyagentos.session_collector import ask
from tinyagentos.session_collector.credential import read_credential, write_credential

_PIN = "ab" * 32


def _controller(request: httpx.Request) -> httpx.Response:
    if request.method == "POST":
        return httpx.Response(201, json={"request_id": "r1", "expires_in": 600})
    return httpx.Response(200, json={
        "status": "accepted", "credential": "taoscol_sentinel",
        "server_cert_fingerprint": _PIN, "tls_port": 6974})


@pytest.mark.parametrize("given,kept", [
    ([], (None, None)),  # a publicly signed certificate, such as a proxy's
    (["--fingerprint", _PIN], (_PIN, 6974)),
])
def test_the_certificate_is_kept_only_when_it_was_how_we_knew_the_controller(
        tmp_path, monkeypatch, given, kept):
    real = httpx.AsyncClient

    def client(**options):
        return real(transport=httpx.MockTransport(_controller))

    monkeypatch.setattr(ask.httpx, "AsyncClient", client)
    path = tmp_path / "collector-credential"
    with pytest.raises(SystemExit) as done:
        ask.main(["--controller", "https://taos.example", "--machine", "workbench",
                  "--credential-file", str(path), *given])
    assert done.value.code == 0
    assert read_credential(path)[1:] == kept


@pytest.mark.parametrize("old_pin,said", [(_PIN, True), (None, False)])
def test_it_is_said_when_a_pinned_certificate_is_no_longer_kept(
        tmp_path, monkeypatch, capsys, old_pin, said):
    real = httpx.AsyncClient
    monkeypatch.setattr(
        ask.httpx, "AsyncClient",
        lambda **options: real(transport=httpx.MockTransport(_controller)))
    path = tmp_path / "collector-credential"
    write_credential(path, "taoscol_older", old_pin, 6974 if old_pin else None)
    with pytest.raises(SystemExit):
        ask.main(["--controller", "https://taos.example", "--machine", "workbench",
                  "--credential-file", str(path)])
    assert ("no certificate is pinned any more" in capsys.readouterr().out) is said
