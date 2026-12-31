"""Tests for the taosctl shared_folders command group."""
from __future__ import annotations

import pytest

from tinyagentos.cli.taosctl import __main__ as cli_main


class _FakeClient:
    def __init__(self, *a, **k):
        self.calls = []
        self.base_url = "http://x"
        self.token = "t"

    def get(self, path, params=None):
        self.calls.append(("GET", path))
        if params:
            self.last_params = params
        if path == "/api/shared-folders":
            # The list endpoint returns a bare list of folders.
            return [{"id": "1", "name": "docs"}]
        return {"items": []}

    def post(self, path, body=None, params=None):
        self.calls.append(("POST", path))
        self.last_body = body
        return {"id": "2", "name": (body or {}).get("name", "x")}

    def put(self, path, body=None):
        self.calls.append(("PUT", path))
        self.last_body = body
        return {"status": "updated"}

    def delete(self, path):
        self.calls.append(("DELETE", path))
        return {"id": "1", "status": "deleted"}

    def patch(self, path, body=None):
        self.calls.append(("PATCH", path))
        self.last_body = body
        return {"status": "updated"}

    def download(self, path, dest):
        self.calls.append(("DOWNLOAD", path))
        self.dest = dest


def _run(monkeypatch, argv, fake):
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    return cli_main.main(argv)


def test_shared_folders_list_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "list"], fake)
    assert rc == 0
    assert ("GET", "/api/shared-folders") in fake.calls


def test_shared_folders_list_with_agent_name_param(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "list", "--agent-name", "alpha"], fake)
    assert rc == 0
    assert ("GET", "/api/shared-folders") in fake.calls
    assert fake.last_params == {"agent_name": "alpha"}


def test_shared_folders_get_filters_list_by_id(monkeypatch):
    # No single-folder GET route exists, so get fetches the list and filters.
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "get", "1"], fake)
    assert rc == 0
    assert ("GET", "/api/shared-folders") in fake.calls


def test_shared_folders_create_sends_post_with_body(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "create", "docs"], fake)
    assert rc == 0
    assert ("POST", "/api/shared-folders") in fake.calls
    assert fake.last_body == {"name": "docs", "description": ""}


def test_shared_folders_create_with_agents(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "create", "docs", "--agents", "a,b"], fake)
    assert rc == 0
    assert fake.last_body == {"name": "docs", "description": "", "agents": ["a", "b"]}


def test_shared_folders_delete_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "delete", "1"], fake)
    assert rc == 0
    assert ("DELETE", "/api/shared-folders/1") in fake.calls


def test_shared_folders_files_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "files", "docs"], fake)
    assert rc == 0
    assert ("GET", "/api/shared-folders/docs/files") in fake.calls


def test_shared_folders_grant_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "grant", "1", "alpha"], fake)
    assert rc == 0
    assert ("POST", "/api/shared-folders/1/access") in fake.calls
    assert fake.last_body == {"agent_name": "alpha", "permission": "readwrite"}


@pytest.mark.parametrize("argv, call, body", [
    (["rename", "1", "ideas"], ("PATCH", "/api/shared-folders/1"), {"name": "ideas"}),
    (["bin"], ("GET", "/api/shared-folders/bin"), None),
    (["restore", "1"], ("POST", "/api/shared-folders/1/restore"), None),
    (["members", "1"], ("GET", "/api/shared-folders/1/access"), None),
    (["read", "docs", "sub/a b.txt"],
     ("DOWNLOAD", "/api/shared-folders/docs/files/sub/a%20b.txt"), None),
    (["grant", "1", "bob", "--person", "--permission", "change", "--subfolder", "in"],
     ("POST", "/api/shared-folders/1/access"),
     {"member_type": "person", "member_id": "bob", "permission": "change", "subfolder": "in"}),
    (["revoke", "1", "agent", "a-1"],
     ("DELETE", "/api/shared-folders/1/access/agent/a-1"), None),
    (["files", "docs", "--path", ""], ("GET", "/api/shared-folders/docs/files?path="), None),
])
def test_shared_folders_member_bin_and_file_verbs(monkeypatch, argv, call, body):
    fake = _FakeClient()
    assert _run(monkeypatch, ["shared_folders", *argv], fake) == 0
    assert call in fake.calls
    if body is not None:
        assert fake.last_body == body


def test_shared_folders_revoke_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "revoke", "1", "alpha"], fake)
    assert rc == 0
    assert ("DELETE", "/api/shared-folders/1/access/alpha") in fake.calls


def test_shared_folders_set_owner_hits_correct_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "set-owner", "1", "bob"], fake)
    assert rc == 0
    assert ("PUT", "/api/shared-folders/1/owner") in fake.calls
    assert fake.last_body == {"username": "bob"}


def test_shared_folders_attach_hits_containers_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "attach", "1", "alpha"], fake)
    assert rc == 0
    assert ("POST", "/api/shared-folders/1/containers") in fake.calls
    assert fake.last_body == {"agent": "alpha"}


def test_shared_folders_detach_hits_containers_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["shared_folders", "detach", "1", "alpha"], fake)
    assert rc == 0
    assert ("DELETE", "/api/shared-folders/1/containers/alpha") in fake.calls
