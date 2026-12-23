"""What the set-up command keeps follows how it knew the controller."""
from __future__ import annotations

import httpx
import pytest

from tinyagentos.session_collector import ask
from tinyagentos.session_collector.credential import read_credential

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
