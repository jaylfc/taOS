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


ADOPTED = {"canonical_id": "strata-20261203-170323", "name": "strata",
           "token": "jwt-secret", "local_token": "local-secret", "llm_key": "key-secret"}


def test_adopt_posts_the_fields_and_keeps_secrets_off_stdout(monkeypatch, tmp_path, capsys):
    soul = tmp_path / "soul.md"
    soul.write_text("I am strata.")
    fake = _FakeClient({("POST", "/api/agents/registry/adopt"): ADOPTED})
    out = tmp_path / "adopt.json"
    assert _run(monkeypatch, ["agent-registry", "adopt", "strata-20261203-170323",
                              "--name", "strata", "--model", "strata", "--memory-mode", "both",
                              "--fallback-model", "m2", "--soul-md-file", str(soul),
                              "--result-out", str(out)], fake) == 0
    assert fake.calls == [("POST", "/api/agents/registry/adopt", {
        "canonical_id": "strata-20261203-170323", "name": "strata", "model": "strata",
        "memory_mode": "both", "fallback_models": ["m2"], "soul_md": "I am strata."})]
    assert json.loads(out.read_text()) == ADOPTED
    assert out.stat().st_mode & 0o077 == 0
    printed = capsys.readouterr().out
    assert "strata" in printed
    for secret in ("jwt-secret", "local-secret", "key-secret"):
        assert secret not in printed


def test_adopt_refuses_an_existing_result_file_before_asking(monkeypatch, tmp_path, capsys):
    out = tmp_path / "adopt.json"
    out.write_text("{}")
    fake = _FakeClient({("POST", "/api/agents/registry/adopt"): ADOPTED})
    try:
        code = _run(monkeypatch, ["agent-registry", "adopt", "strata-20261203-170323",
                                  "--result-out", str(out)], fake)
    except SystemExit as exc:
        code = exc.code
    assert code != 0
    assert "already exists" in capsys.readouterr().err
    assert fake.calls == []
    assert out.read_text() == "{}"


def test_adopt_fails_on_an_unwritable_result_file_before_asking(monkeypatch, tmp_path):
    fake = _FakeClient({("POST", "/api/agents/registry/adopt"): ADOPTED})
    out = tmp_path / "missing-dir" / "adopt.json"
    try:
        _run(monkeypatch, ["agent-registry", "adopt", "strata-20261203-170323",
                           "--result-out", str(out)], fake)
    except (OSError, SystemExit):
        pass
    assert fake.calls == []


def test_adopt_removes_the_result_file_when_the_request_fails(monkeypatch, tmp_path):
    class _Refusing(_FakeClient):
        def post(self, path, body=None, params=None, json=None):
            self.calls.append(("POST", path, body))
            raise RuntimeError("409 already adopted")

    fake = _Refusing({})
    out = tmp_path / "adopt.json"
    try:
        _run(monkeypatch, ["agent-registry", "adopt", "strata-20261203-170323",
                           "--result-out", str(out)], fake)
    except Exception:  # noqa: BLE001 - the CLI may report or re-raise
        pass
    assert len(fake.calls) == 1
    assert not out.exists()
