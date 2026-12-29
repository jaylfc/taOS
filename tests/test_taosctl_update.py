"""`taosctl update`: each verb reaches the right route of the update plan."""
from __future__ import annotations

import pytest

from tinyagentos.cli.taosctl import __main__ as cli_main

PLAN = "/api/updates/plan"


class _FakeClient:
    base_url, token = "http://x", "t"

    def __init__(self):
        self.calls = []

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return {"ok": True}

    def post(self, path, body=None, params=None, json=None):
        self.calls.append(("POST", path, body))
        return {"ok": True}


@pytest.mark.parametrize("argv, call", [
    (["all"], ("POST", PLAN, {"accept_old_workers_not_served": False})),
    (["all", "--accept-old-workers-not-served"], ("POST", PLAN, {"accept_old_workers_not_served": True})),
    (["status"], ("GET", PLAN, None)),
    (["retry"], ("POST", f"{PLAN}/retry", {"device": None})),
    (["retry", "worker:a:1"], ("POST", f"{PLAN}/retry", {"device": "worker:a:1"})),
    (["leave-out", "worker:a:1"], ("POST", f"{PLAN}/leave-out", {"device": "worker:a:1"})),
    (["stop"], ("POST", f"{PLAN}/stop", {})),
])
def test_verbs(monkeypatch, argv, call):
    fake = _FakeClient()
    monkeypatch.setattr(cli_main, "TaosClient", lambda **_k: fake)
    assert cli_main.main(["--json", "update", *argv]) == 0
    assert fake.calls == [call]


def test_leave_out_needs_a_device():
    with pytest.raises(SystemExit) as stopped:
        cli_main.main(["update", "leave-out"])
    assert stopped.value.code == 2
