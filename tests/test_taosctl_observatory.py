"""Tests for the taosctl observatory command group."""
from __future__ import annotations

import json
import time

import pytest

from tinyagentos.cli.taosctl import client as cli_client
from tinyagentos.cli.taosctl import __main__ as cli_main


class _FakeClient:
    def __init__(self, *a, **k):
        self.calls = []
        self.base_url = "http://x"
        self.token = "t"
        self._raise = None

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        if self._raise:
            raise self._raise
        return {"global": False, "lanes": {}}

    def post(self, path, body=None, params=None, json=None):
        self.calls.append(("POST", path, body))
        if self._raise:
            raise self._raise
        return {"ok": True}


def _run(monkeypatch, argv, fake):
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    return cli_main.main(argv)


def test_fleet_calls_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "fleet"], fake)
    assert rc == 0
    assert ("GET", "/api/observatory/fleet", None) in fake.calls


def test_pause_status_calls_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "pause-status"], fake)
    assert rc == 0
    assert ("GET", "/api/observatory/pause", None) in fake.calls


def test_pause_global_by_default(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "pause"], fake)
    assert rc == 0
    assert ("POST", "/api/observatory/pause",
            {"scope": "global", "paused": True}) in fake.calls


def test_pause_specific_lane(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "pause", "owl-lane-1"], fake)
    assert rc == 0
    assert ("POST", "/api/observatory/pause",
            {"scope": "owl-lane-1", "paused": True}) in fake.calls


def test_resume_sends_paused_false(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "resume", "owl-lane-1"], fake)
    assert rc == 0
    assert ("POST", "/api/observatory/pause",
            {"scope": "owl-lane-1", "paused": False}) in fake.calls


def test_throttle_status_calls_endpoint(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "throttle-status"], fake)
    assert rc == 0
    assert ("GET", "/api/observatory/throttle", None) in fake.calls


def test_throttle_set_max(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "throttle", "owl-lane-1", "--max", "3"], fake)
    assert rc == 0
    assert ("POST", "/api/observatory/throttle",
            {"scope": "owl-lane-1", "max_concurrent": 3}) in fake.calls


def test_throttle_clear_global_sends_null(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "throttle", "--clear"], fake)
    assert rc == 0
    assert ("POST", "/api/observatory/throttle",
            {"scope": "global", "max_concurrent": None}) in fake.calls


def test_throttle_clear_specific_lane_sends_null(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["observatory", "throttle", "owl-lane-1", "--clear"], fake)
    assert rc == 0
    assert ("POST", "/api/observatory/throttle",
            {"scope": "owl-lane-1", "max_concurrent": None}) in fake.calls


def test_throttle_requires_max_or_clear(monkeypatch):
    fake = _FakeClient()
    with pytest.raises(SystemExit):
        _run(monkeypatch, ["observatory", "throttle", "owl-lane-1"], fake)


def test_throttle_rejects_nonpositive_max(monkeypatch):
    fake = _FakeClient()
    with pytest.raises(SystemExit):
        _run(monkeypatch, ["observatory", "throttle", "--max", "0"], fake)


def test_api_error_maps_to_exit_2(monkeypatch, capsys):
    fake = _FakeClient()
    fake._raise = cli_client.ApiError(403, "forbidden")
    rc = _run(monkeypatch, ["observatory", "pause"], fake)
    assert rc == 2
    assert "forbidden" in capsys.readouterr().err


def test_transport_error_maps_to_exit_1(monkeypatch, capsys):
    fake = _FakeClient()
    fake._raise = cli_client.TransportError("cannot reach http://x: refused")
    rc = _run(monkeypatch, ["observatory", "fleet"], fake)
    assert rc == 1
    assert "cannot reach" in capsys.readouterr().err


_ANSWER = {
    "hits": [{"id": "1", "agent": "ann", "created_at": 1798050000.0, "kind": "tool_result", "tool": "grep",
              "model": None, "trace_id": None, "text": "no such \x1b[31mfile", "failed": True}],
    "complete": False, "stopped": "files", "next_cursor": "abc",
    "unreadable": [{"agent": "ann", "bucket": "2026-12-23T10", "source": "db", "error": "file is not a database"}],
}


class _SearchClient(_FakeClient):
    def get(self, path, params=None):
        super().get(path, params)
        return _ANSWER


def test_search_sends_the_filters(monkeypatch):
    fake = _SearchClient()
    rc = _run(monkeypatch, ["observatory", "search", "no such file", "--agent", "ann", "--kind", "tool_result",
                            "--errors-only", "--since", "1798000000", "--limit", "5", "--cursor", "xyz"], fake)
    assert rc == 0
    (_, path, params), = fake.calls
    assert path == "/api/trace/search"
    assert {k: v for k, v in params.items() if v is not None} == {
        "q": "no such file", "agent": "ann", "kind": "tool_result", "errors_only": "true",
        "since": 1798000000.0, "limit": 5, "cursor": "xyz"}


def test_search_takes_an_age_as_time(monkeypatch):
    fake = _SearchClient()
    before = time.time()
    assert _run(monkeypatch, ["observatory", "search", "x", "--since", "2h"], fake) == 0
    assert before - 7200 <= fake.calls[0][2]["since"] <= time.time() - 7200
    for wrong in ("soon", "h", "nan", "2w", ""):
        with pytest.raises(SystemExit):
            _run(monkeypatch, ["observatory", "search", "x", "--since", wrong], fake)


def test_search_prints_lines_and_says_what_is_missing(monkeypatch, capsys):
    assert _run(monkeypatch, ["observatory", "search", "file"], _SearchClient()) == 0
    out, err = capsys.readouterr()
    assert "ann  tool_result grep  FAILED  no such" in out and "\x1b" not in out
    assert "could not read ann 2026-12-23T10 (db): file is not a database" in err and "--cursor abc" in err


@pytest.mark.parametrize("argv", [["--json", "observatory", "search", "file"],
                                  ["observatory", "search", "file", "--json"]])
def test_search_json_is_the_whole_answer(monkeypatch, capsys, argv):
    assert _run(monkeypatch, argv, _SearchClient()) == 0
    assert json.loads(capsys.readouterr().out) == _ANSWER


_PAGE_1 = {
    "groups": [{"kind": "error", "tool": None, "text": "connect to <addr> timed out",
                "count": 2, "agents": ["ann"], "first_seen": 1798050000.0,
                "last_seen": 1798050600.0, "examples": ["e1", "e2"]}],
    "complete": False, "stopped": "files", "next_cursor": "page2", "unreadable": [],
}
_PAGE_2 = {
    "groups": [{"kind": "error", "tool": None, "text": "connect to <addr> timed out",
                "count": 3, "agents": ["bob"], "first_seen": 1798040000.0,
                "last_seen": 1798050900.0, "examples": ["e3"]},
               {"kind": "tool_result", "tool": "grep", "text": "grep: <path>: No such file",
                "count": 1, "agents": ["ann"], "first_seen": 1798050100.0,
                "last_seen": 1798050100.0, "examples": ["e9"]}],
    "complete": True, "stopped": None, "next_cursor": None,
    "unreadable": [{"agent": "ann", "bucket": "2026-12-23T10", "source": "db",
                    "error": "file is not a database"}],
}


class _FailuresClient(_FakeClient):
    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        if self._raise:
            raise self._raise
        return _PAGE_2 if (params or {}).get("cursor") == "page2" else _PAGE_1


def test_failures_goes_on_until_complete_and_adds_the_counts_up(monkeypatch, capsys):
    fake = _FailuresClient()
    rc = _run(monkeypatch, ["observatory", "failures", "--since", "1798000000"], fake)
    assert rc == 0
    assert [c[2]["cursor"] for c in fake.calls] == [None, "page2"]
    assert all(c[1] == "/api/trace/failures" for c in fake.calls)
    out, err = capsys.readouterr()
    assert "5x  error  connect to <addr> timed out" in out
    assert "agents: ann, bob" in out and "e1, e2, e3" in out
    assert "1x  tool_result grep  grep: <path>: No such file" in out
    assert "could not read ann 2026-12-23T10 (db): file is not a database" in err


def test_failures_json_is_the_merged_answer(monkeypatch, capsys):
    fake = _FailuresClient()
    assert _run(monkeypatch, ["observatory", "failures", "--json"], fake) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["complete"] is True and answer["next_cursor"] is None
    top, = [g for g in answer["groups"] if g["count"] == 5]
    assert top["agents"] == ["ann", "bob"] and top["examples"] == ["e1", "e2", "e3"]
    assert top["first_seen"] == 1798040000.0 and top["last_seen"] == 1798050900.0


def test_failures_example_ids_are_sanitized_before_printing(monkeypatch, capsys):
    page = {"groups": [{"kind": "tool_result", "tool": "read", "key": "disk full",
                        "text": "disk full", "count": 2, "agents": ["a1"],
                        "first_seen": 1.0, "last_seen": 2.0,
                        "examples": ["e1\x1b[2J\x1b[H", "e2"]}],
            "total_groups": 1, "complete": True, "next_cursor": None, "unreadable": []}
    class _OnePage(_FailuresClient):
        def __init__(self, page):
            super().__init__()
            self._page = page

        def get(self, path, params=None):
            return self._page

    rc = _run(monkeypatch, ["observatory", "failures"], _OnePage(page))
    assert rc == 0
    out = capsys.readouterr().out
    assert "disk full" in out  # the custom page really was served
    assert "\x1b" not in out
    assert "e.g. e1" in out
