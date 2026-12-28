"""taosctl agent-registry export / import / mark-moved send the right requests."""
from __future__ import annotations

import json

from tinyagentos.cli.taosctl import __main__ as cli_main


class _FakeClient:
    def __init__(self, replies):
        self.calls = []
        self.replies = replies

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return self.replies.get(("GET", path), {"ok": True})

    def post(self, path, body=None, params=None, json=None):
        self.calls.append(("POST", path, body))
        return self.replies.get(("POST", path), {"ok": True})


def _run(monkeypatch, argv, fake):
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    return cli_main.main(argv)


DOC = {"format": "taos-agent-registry-export", "version": 1, "source": "src",
       "agents": [{"canonical_id": "a-20261201-000000"}], "sponsorships": []}


def test_export_writes_the_document_to_a_file(monkeypatch, tmp_path):
    fake = _FakeClient({("GET", "/api/agents/registry/export"): DOC})
    out = tmp_path / "registry.json"
    assert _run(monkeypatch, ["agent-registry", "export", "--source", "src",
                              "--out", str(out)], fake) == 0
    assert fake.calls == [("GET", "/api/agents/registry/export", {"source": "src"})]
    assert json.loads(out.read_text()) == DOC
    assert out.stat().st_mode & 0o077 == 0


def test_import_posts_the_file_and_saves_the_result(monkeypatch, tmp_path):
    src = tmp_path / "registry.json"
    src.write_text(json.dumps(DOC))
    result = {"rows": [{"canonical_id": "a-20261201-000000", "outcome": "imported"}]}
    fake = _FakeClient({("POST", "/api/agents/registry/import"): result})
    res_file = tmp_path / "result.json"
    assert _run(monkeypatch, ["agent-registry", "import", str(src), "--include-inactive",
                              "--result-out", str(res_file)], fake) == 0
    assert fake.calls == [("POST", "/api/agents/registry/import",
                           {"document": DOC, "include_inactive": True})]
    assert json.loads(res_file.read_text()) == result


def test_mark_moved_sends_only_rows_the_controller_holds(monkeypatch, tmp_path):
    res_file = tmp_path / "result.json"
    res_file.write_text(json.dumps({"rows": [
        {"canonical_id": "a", "outcome": "imported"},
        {"canonical_id": "b", "outcome": "unchanged"},
        {"canonical_id": "c", "outcome": "skipped_inactive"},
    ]}))
    fake = _FakeClient({})
    assert _run(monkeypatch, ["agent-registry", "mark-moved", "--controller",
                              "http://controller.test:6969", "--result", str(res_file)],
                fake) == 0
    assert fake.calls == [("POST", "/api/agents/registry/mark-moved",
                           {"controller": "http://controller.test:6969",
                            "canonical_ids": ["a", "b"]})]
