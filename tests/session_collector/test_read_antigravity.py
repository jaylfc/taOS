"""What a line of an Antigravity CLI session says, and what it must not."""
from __future__ import annotations

import json

import pytest

from tinyagentos.coding_live.pages import MAX_TEXT_BYTES, MAX_TITLE, clean
from tinyagentos.session_collector import read_antigravity as agy
from tinyagentos.session_collector.read_session import CannotRead, Line

ID = "12345678-1234-1234-1234-123456789abc"
AT = "2026-12-24T15:15:19Z"
SHOWN = "2026-12-24T15:15:19+00:00"


def line(**over):
    base = {
        "step_index": 0,
        "source": "USER_EXPLICIT",
        "type": "USER_INPUT",
        "status": "DONE",
        "created_at": AT,
        "content": "<USER_REQUEST>hello</USER_REQUEST>",
    }
    base.update(over)
    return base


def planner(**over):
    return line(type="PLANNER_RESPONSE", source="MODEL", **over)


def generic(**over):
    return line(type="GENERIC", source="TOOL", **over)


def transcript(home):
    path = home / ".gemini" / "antigravity-cli" / "brain" / ID / ".system_generated" / "logs" / "transcript.jsonl"
    return path


def test_user_words_leave_out_what_the_program_added():
    secret = "session-token-added"
    content = (
        f"preamble <USER_REQUEST>Fix the door\nplease</USER_REQUEST>"
        f"<ADDITIONAL_METADATA>{secret}</ADDITIONAL_METADATA>"
    )
    got = agy.understand(line(content=content))
    assert got == Line(entries=[{"kind": "user", "text": "Fix the door\nplease", "at": SHOWN}])
    assert secret not in json.dumps(got.entries)
    assert "preamble" not in json.dumps(got.entries)
    assert "ADDITIONAL_METADATA" not in json.dumps(got.entries)


def test_user_words_without_the_pair_are_unknown():
    for content in (
        "Fix the door",
        "<USER_REQUEST>no closing tag",
        "</USER_REQUEST>backwards<USER_REQUEST>",
        "",
        None,
        5,
    ):
        assert agy.understand(line(content=content)) == Line(unknown=1)
    empty = agy.understand(line(content="<USER_REQUEST>   </USER_REQUEST><ADDITIONAL_METADATA>secret</ADDITIONAL_METADATA>"))
    assert empty == Line()
    assert "secret" not in json.dumps(empty.entries)


def test_input_the_person_did_not_type_is_left_out():
    for source in ("SYSTEM", "CONTEXT", None):
        got = agy.understand(line(source=source, content="<USER_REQUEST>not typed</USER_REQUEST>"))
        assert got == Line()
        assert "not typed" not in json.dumps(got.entries)


def test_thinking_is_never_shown():
    secret = "the plan to use the password"
    got = agy.understand(planner(content="I will fix the door.", thinking=secret, model="gemini-hidden-model"))
    assert got == Line(entries=[{"kind": "agent", "text": "I will fix the door.", "at": SHOWN}])
    assert secret not in json.dumps(got.entries)


def test_an_answer_may_have_no_words():
    for content in ("", "   ", None):
        got = agy.understand(planner(content=content, tool_calls=[{"name": "read_file", "args": {}}]))
        assert [e["kind"] for e in got.entries] == ["tool"]
        assert got.unknown == 0


def test_three_calls_in_one_answer_and_their_three_results():
    secret = "echo hunter2"
    answer = planner(step_index=10, content="Doing three things.", thinking="hidden", tool_calls=[
        {"name": "run_command", "args": {"CommandLine": secret, "toolSummary": "Say one"}},
        {"name": "read_file", "args": {"path": "/tmp/a"}},
        {"name": "search_web", "args": {"query": "doors"}},
    ])
    got = agy.understand(answer)
    assert [(e["kind"], e.get("text") or e.get("tool")) for e in got.entries] == [
        ("agent", "Doing three things."), ("tool", "Bash"), ("tool", "Read"), ("tool", "WebSearch")]
    tools = got.entries[1:]
    assert [e["call"] for e in tools] == ["11", "12", "13"]
    assert tools[0]["title"] == "Say one" and "title" not in tools[1] and "title" not in tools[2]
    assert secret not in json.dumps(got.entries) and "hidden" not in json.dumps(got.entries)
    assert agy.outcome(answer, "11") is None
    results = [generic(step_index=11 + i, status="DONE", content=text) for i, text in enumerate(("one", "the file", "hits"))]
    assert [agy.understand(row).finished for row in results] == [{"11": True}, {"12": True}, {"13": True}]
    assert [agy.outcome(row, str(11 + i)) for i, row in enumerate(results)] == ["one", "the file", "hits"]
    for row in results:
        understood = agy.understand(row)
        assert understood.entries == [] and understood.unknown == 0
        assert row["content"] not in json.dumps(understood.entries)


def test_an_error_result_is_not_good():
    row = generic(step_index=4, status="ERROR", content="boom")
    got = agy.understand(row)
    assert got == Line(finished={"4": False})
    assert "boom" not in json.dumps(got.entries)
    assert agy.outcome(row, "4") == "boom"


def test_an_invalid_result_is_not_good():
    row = generic(step_index=5, status="INVALID", content="nope")
    assert agy.understand(row) == Line(finished={"5": False})
    assert agy.outcome(row, "5") == "nope"


def test_a_running_result_means_the_call_is_over():
    row = generic(step_index=6, status="RUNNING", content="started")
    got = agy.understand(row)
    assert got == Line(finished={"6": True})
    assert "started" not in json.dumps(got.entries)
    assert agy.outcome(row, "6") == "started"


def test_a_done_result_is_good():
    row = generic(step_index=7, status="DONE", content="ok")
    assert agy.understand(row) == Line(finished={"7": True})
    assert agy.outcome(row, "7") == "ok"


def test_a_system_message_is_not_shown():
    got = agy.understand(line(type="SYSTEM_MESSAGE", source="SYSTEM", content="keep this secret"))
    assert got == Line()
    assert "secret" not in json.dumps(got.entries)


def test_a_checkpoint_is_the_summary_note():
    got = agy.understand(line(type="CHECKPOINT", source="SYSTEM", content="the whole earlier transcript"))
    assert got == Line(entries=[{"kind": "note", "text": "The earlier part was summarised", "at": SHOWN}])
    assert "transcript" not in json.dumps(got.entries)


def test_a_time_without_a_zone_is_left_out():
    got = agy.understand(line(content="<USER_REQUEST>hi</USER_REQUEST>", created_at="2026-12-24T15:15:19"))
    assert got.entries == [{"kind": "user", "text": "hi"}]


def test_an_unknown_type_is_counted():
    for kind in ("BRAND_NEW", "", None, 5, ["USER_INPUT"]):
        row = line(type=kind, content="secret words")
        got = agy.understand(row)
        assert got == Line(unknown=1)
        assert "secret" not in json.dumps(got.entries)
    bare = line()
    del bare["type"]
    assert agy.understand(bare) == Line(unknown=1)


def test_tool_names_are_the_ones_devices_know():
    table = [
        ("run_command", "Bash"),
        ("manage_task", "Bash"),
        ("schedule", "Bash"),
        ("read_file", "Read"),
        ("edit_file", "Edit"),
        ("write_file", "Write"),
        ("search_web", "WebSearch"),
        ("invoke_subagent", "Agent"),
        ("manage_subagents", "Agent"),
        ("list_dir", "list_dir"),
        ("a" * 64, "a" * 64),
        ("a" * 65, "tool"),
        ("has space", "tool"),
        ("", "tool"),
        (5, "tool"),
    ]
    calls = [{"name": name, "args": {"toolSummary": "not a title", "path": "/tmp/secret"}} for name, _ in table]
    got = agy.understand(planner(content=None, tool_calls=calls))
    assert [e["tool"] for e in got.entries] == [tool for _, tool in table]
    assert [e["call"] for e in got.entries] == [str(i) for i in range(1, len(table) + 1)]
    assert all("title" not in e or e["tool"] == "Bash" and e is got.entries[0] for e in got.entries)
    # Only run_command is titled, and nothing from the arguments is in the entry.
    assert got.entries[0]["title"] == "not a title"
    assert all("title" not in e for e in got.entries[1:])
    dumped = json.dumps(got.entries)
    assert "/tmp/secret" not in dumped and "toolSummary" not in dumped


def test_a_command_never_appears_in_what_is_understood():
    secret = "mysql -phunter2"
    path = "/home/secret/key.pem"
    row = planner(step_index=7, content=None, tool_calls=[
        {"name": "run_command", "args": {"CommandLine": secret, "Cwd": path, "toolSummary": "  Look\nat   the table  "}},
        {"name": "read_file", "args": {"path": path}},
        {"name": "manage_task", "args": {"CommandLine": secret, "toolSummary": "Do not title this"}},
    ])
    got = agy.understand(row)
    dumped = json.dumps(got.entries)
    assert secret not in dumped and path not in dumped and "CommandLine" not in dumped
    assert [e["tool"] for e in got.entries] == ["Bash", "Read", "Bash"]
    assert [e["call"] for e in got.entries] == ["8", "9", "10"]
    assert got.entries[0]["title"] == "Look at the table"
    assert "title" not in got.entries[1] and "title" not in got.entries[2]


def test_a_title_is_cleaned_and_cut():
    summary = "  Look \x1b[2J at\tthe   " + "x" * 400
    row = planner(content=None, tool_calls=[{"name": "run_command", "args": {"CommandLine": "secret-cmd", "toolSummary": summary}}])
    title = agy.understand(row).entries[0]["title"]
    assert title == " ".join(clean(summary, MAX_TITLE)[0].split())
    assert "secret-cmd" not in title and "\t" not in title and "\x1b" not in title
    assert len(title.encode()) <= MAX_TITLE


def test_a_step_is_the_command_line_or_the_arguments():
    row = planner(step_index=4, content="On it.", tool_calls=[
        {"name": "run_command", "args": {"CommandLine": "make a\nmake b", "toolSummary": "Build", "Cwd": "/tmp/work"}},
        {"name": "read_file", "args": {"path": "/tmp/a", "limit": 3}},
        {"name": "manage_task", "args": {"CommandLine": "echo no", "name": "job"}},
        {"name": "write_file", "args": {"path": "/tmp/a", "data": {"n": 1}}},
        {"name": "edit_file", "args": {"dry_run": False}},
        {"name": "run_command", "args": {"toolSummary": "Just a label"}},
    ])
    assert "make a" not in json.dumps(agy.understand(row).entries)
    assert agy.step(row, 0) is None
    assert agy.step(row, 1) == ("5", "make a\nmake b")
    assert agy.step(row, 2) == ("6", "path: /tmp/a\nlimit: 3")
    assert agy.step(row, 3) == ("7", "CommandLine: echo no\nname: job")
    assert agy.step(row, 4) == ("8", 'path: /tmp/a\ndata: {"n": 1}')
    assert agy.step(row, 5) == ("9", "dry_run: false")
    assert agy.step(row, 6) == ("10", "")
    assert agy.step(row, 7) is None


def test_the_outcome_is_the_content_of_that_result():
    row = generic(step_index=8, status="DONE", content="the file")
    assert agy.outcome(row, "8") == "the file"
    assert agy.outcome(row, "9") is None
    assert agy.outcome(planner(step_index=8, content="the file"), "8") is None
    assert agy.outcome(generic(step_index=8, content=""), "8") == ""
    assert agy.outcome(generic(step_index=8, content=12), "8") is None
    missing = generic(step_index=8, status="DONE")
    del missing["content"]
    assert agy.outcome(missing, "8") is None
    assert agy.understand(missing) == Line(finished={"8": True})


def test_wrong_types_never_raise():
    text_index = planner(
        step_index="nope",
        content="hello",
        tool_calls=[{"name": "run_command", "args": {"CommandLine": "rm -rf /", "toolSummary": "Clean"}}],
    )
    got = agy.understand(text_index)
    assert got.entries[0] == {"kind": "agent", "text": "hello", "at": SHOWN}
    assert got.entries[1]["kind"] == "tool" and got.entries[1]["tool"] == "Bash"
    assert got.entries[1]["title"] == "Clean" and "call" not in got.entries[1]
    assert got.unknown == 0 and "rm -rf /" not in json.dumps(got.entries)
    assert agy.step(text_index, 0) is None and agy.step(text_index, 1) is None

    bad_calls = planner(content="still here", tool_calls={"name": "read_file", "args": {"path": "/etc/passwd"}})
    got = agy.understand(bad_calls)
    assert got == Line(entries=[{"kind": "agent", "text": "still here", "at": SHOWN}])
    assert "/etc/passwd" not in json.dumps(got.entries)

    numbered = planner(content=12345, tool_calls=[{"name": "read_file", "args": {"path": "/tmp/a"}}])
    got = agy.understand(numbered)
    assert got.entries == [{"kind": "tool", "tool": "Read", "call": "1", "at": SHOWN}]
    assert "12345" not in json.dumps(got.entries)
    numbered_result = generic(step_index=3, content=99, status="DONE")
    assert agy.outcome(numbered_result, "3") is None
    assert agy.understand(numbered_result) == Line(finished={"3": True})

    no_args = planner(content=None, tool_calls=[{"name": "run_command"}, {"name": "read_file"}])
    got = agy.understand(no_args)
    assert got.entries == [
        {"kind": "tool", "tool": "Bash", "call": "1", "at": SHOWN},
        {"kind": "tool", "tool": "Read", "call": "2", "at": SHOWN},
    ]
    assert agy.step(no_args, 0) == ("1", "") and agy.step(no_args, 1) == ("2", "")

    listed = planner(content=None, tool_calls=[{"name": "run_command", "args": ["rm", "-rf", "/"]}])
    assert "rm" not in json.dumps(agy.understand(listed).entries)
    assert agy.step(listed, 0) == ("1", "")

    mixed = planner(content=None, tool_calls=["read_file", {"name": "read_file", "args": {"path": "/tmp/a"}}])
    got = agy.understand(mixed)
    assert got.unknown == 1
    assert got.entries == [{"kind": "tool", "tool": "Read", "call": "2", "at": SHOWN}]
    assert agy.step(mixed, 0) == ("2", "path: /tmp/a")

    flagged = planner(step_index=True, content="x", tool_calls=[{"name": "read_file", "args": {"path": "p"}}])
    got = agy.understand(flagged)
    assert got.entries[0]["text"] == "x" and "call" not in got.entries[1]
    assert agy.step(flagged, 1) is None

    bad_generic = generic(step_index="4", status="ERROR", content="boom")
    assert agy.understand(bad_generic) == Line(unknown=1)
    assert agy.outcome(bad_generic, "4") is None


def test_a_status_that_is_no_word_never_raises():
    for status in ([], {}, ["DONE"], None, 5, True):
        assert agy.understand(generic(step_index=3, status=status, content="ok")) == Line()


def test_long_words_are_cut_clean():
    words = "a\x1b[2Jb" + "c" * 5000
    got = agy.understand(planner(content=words))
    entry = got.entries[0]
    assert entry["text"].startswith("a[2Jb") and entry["cut"] is True
    assert len(entry["text"].encode()) <= MAX_TEXT_BYTES
    assert "\x1b" not in entry["text"]


def test_a_bad_session_id_is_refused(tmp_path):
    path = transcript(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{}\n")
    for bad in ("../x", "*", ID.upper(), "", ID + "/..", "not-a-uuid", ID + " ", f"{ID}/transcript"):
        with pytest.raises(CannotRead):
            agy.session_file(bad, str(tmp_path))


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(CannotRead):
        agy.session_file(ID, str(tmp_path))


def test_a_file_that_is_there_is_the_transcript(tmp_path):
    path = transcript(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text('{"type": "SYSTEM_MESSAGE"}\n')
    assert agy.session_file(ID, str(tmp_path)) == str(path)
