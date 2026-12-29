"""taosctl agents start / stop / pause / resume: the dock panel's actions for agents and scripts."""
from __future__ import annotations

import pytest

from tinyagentos.cli.taosctl import __main__ as cli_main


class _FakeClient:
    def __init__(self):
        self.calls = []
        self.base_url = "http://x"
        self.token = "t"

    def post(self, path, body=None, params=None, json=None):
        self.calls.append(("POST", path, body))
        return {"ok": True}


@pytest.mark.parametrize("verb", ["start", "stop", "pause", "resume"])
def test_lifecycle_verb_posts_once_to_the_controller_route(monkeypatch, verb):
    fake = _FakeClient()
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    assert cli_main.main(["agents", verb, "my agent/1"]) == 0
    assert fake.calls == [("POST", f"/api/agents/my%20agent%2F1/{verb}", None)]
