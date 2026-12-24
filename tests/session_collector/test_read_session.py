"""A page of a Claude Code session: what is in it, and above all what is not."""
from __future__ import annotations

import json
import os
import time
import tracemalloc

import pytest

from tinyagentos.session_collector import read_claude_code as claude
from tinyagentos.session_collector import read_session
from tinyagentos.coding_live.pages import (
    MAX_BODY_BYTES, MAX_ENTRIES, MAX_OUTPUT, MAX_PAGE_BYTES, InvalidAnswer, parse_answer,
)
from tinyagentos.session_collector.read_session import MAX_LINE, CannotRead, Moved, read_page, read_step

ID = "12345678-1234-1234-1234-123456789abc"
AT = "2026-12-23T15:00:00+00:00"


def typed(text, **more):
    return {"type": "user", "timestamp": AT, "origin": {"kind": "human"}, "message": {"role": "user", "content": text}, **more}


def said(*blocks, **more):
    return {"type": "assistant", "timestamp": AT, "message": {"content": [
        {"type": "text", "text": b} if isinstance(b, str) else b for b in blocks]}, **more}


def tool(call, name="Bash", **given):
    return {"type": "tool_use", "id": call, "name": name, "input": given}


def result(call, text="ok", error=False):
    return {"type": "user", "timestamp": AT, "message": {"content": [
        {"type": "tool_result", "tool_use_id": call, "content": text, "is_error": error}]}}


def write(path, *lines, end="\n"):
    path.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + end)
    return str(path)


def page(path, **where):
    got = read_page(path, claude.understand, **where)
    body = json.dumps({"ask": "0" * 32, "page": got}).encode()
    parse_answer(body)  # whatever the file holds, the controller takes the page
    assert len(body) < MAX_BODY_BYTES
    return got


def texts(got):
    return [e.get("text") or e.get("title") or e["tool"] for e in got["entries"]]


def test_the_talk_in_its_order(tmp_path):
    got = page(write(tmp_path / "s", typed("Fix it"), said("Looking.", tool("t1", description="Run the tests")),
                     result("t1"), said("Done.")))
    assert [e["kind"] for e in got["entries"]] == ["user", "agent", "tool", "agent"]
    assert texts(got) == ["Fix it", "Looking.", "Run the tests", "Done."]
    assert got["entries"][2]["ok"] is True and got["entries"][0]["at"] == AT
    assert got["older"] is None and got["left_out"] == 0 and got["finished"] == {}


def test_a_command_its_output_and_a_file_never_leave(tmp_path):
    secret = "hunter2-secret"
    got = page(write(
        tmp_path / "s",
        said(tool("t1", command=f"mysql -p{secret}", description="Look at the table"), tool("t2", "Read", file_path=f"/x/{secret}")),
        result("t1", secret, error=True), {**result("t2", secret), "toolUseResult": {"stdout": secret}},
        said({"type": "thinking", "thinking": secret}, {"type": "web_search_tool_result", "content": secret})))
    assert secret not in json.dumps(got)
    assert [(e["tool"], e.get("title"), e["ok"]) for e in got["entries"]] == [("Bash", "Look at the table", False), ("Read", None, True)]


def step(path, entry, got=None):
    place = page(path)["newest"].split("-")[0] + "-" + entry["id"]
    answer = read_step(path, place, claude.step, claude.outcome)
    parse_answer(json.dumps({"ask": "0" * 32, "step": answer}).encode())
    return answer


def test_a_step_by_its_place(tmp_path):
    path = write(tmp_path / "s", said("Two at once.", tool("t1", command="make a\nmake b"), tool("t2", "Read", file_path="/x", limit=3)),
                 result("t2", "the file"), typed("t1 is a word here"), result("t1", "a\x1b[31m\nb"), said(tool("t3", command="sleep 9")))
    entries = page(path)["entries"]
    assert step(path, entries[1]) == {"command": "make a\nmake b", "command_cut": False, "output": "a[31m\nb", "output_end": None, "left_out": 0, "unread": False}
    assert (step(path, entries[2])["command"], step(path, entries[2])["output"]) == ("file_path: /x\nlimit: 3", "the file")
    assert step(path, entries[4])["output"] is None  # still runs
    for not_a_step in (entries[0], entries[3], {"id": entries[1]["id"][:-1] + "9"}):
        with pytest.raises(CannotRead):
            step(path, not_a_step)
    for at in ("1-0.0", f"{os.stat(path).st_ino:x}-7.0"):
        with pytest.raises(Moved):
            read_step(path, at, claude.step, claude.outcome)


def test_a_long_output_shows_its_beginning_and_its_end(tmp_path):
    words = "begin " + "\u00e4" * 60_000 + "x" * 9000 + " the error"
    path = write(tmp_path / "s", said(tool("t1", command="c" * 7000)), "x" * (MAX_LINE + 5), result("t1", words))
    got = step(path, page(path)["entries"][0])
    assert got["command_cut"] is True and len(got["command"]) == 6 * 1024
    assert got["output"].startswith("begin ") and got["output_end"].endswith(" the error")
    assert got["left_out"] == len(words.encode()) - 12 * 1024
    assert len(got["output"].encode()) <= 4 * 1024 and len(got["output_end"]) == 8 * 1024


def test_parts_of_an_output(tmp_path):
    path = write(tmp_path / "s", said(tool("t1", "Read")), {"type": "user", "timestamp": AT, "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "one"}, {"type": "image", "source": {"data": "AAAA"}}, 5]}]}})
    assert step(path, page(path)["entries"][0])["output"] == "one\n(image)"


def test_a_description_that_is_content_stays(tmp_path):
    got = page(write(tmp_path / "s", said(tool("t1", "mcp__issues__create", description="private words"), tool("t2", "Edit", description="x"))))
    assert "private" not in json.dumps(got) and not any("title" in e for e in got["entries"])


@pytest.mark.parametrize("at", ["secret", "2026-12-23", 5, None, "2026-12-23T15:00:00"])
def test_a_time_that_is_none_is_left_out(tmp_path, at):
    assert "at" not in page(write(tmp_path / "s", typed("x", timestamp=at)))["entries"][0]


def test_words_without_a_writer_are_counted(tmp_path):
    line = typed("old version")
    del line["origin"]
    got = page(write(tmp_path / "s", line, result("t1")))
    assert got["entries"] == [] and got["left_out"] == 1


@pytest.mark.parametrize("line", [
    {**typed("mail"), "origin": {"kind": "channel"}}, {**typed("note"), "origin": {"kind": "task-notification"}},
    {**typed("program"), "isMeta": True}, {**typed("helper"), "isSidechain": True},
    {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "prompt", "prompt": "x", "origin": {"kind": "channel"}}},
    {"type": "attachment", "attachment": {"type": "critical_system_reminder", "content": "x"}},
])
def test_what_nobody_typed_is_not_shown_as_typed(tmp_path, line):
    assert page(write(tmp_path / "s", line))["entries"] == []


@pytest.mark.parametrize("words", [
    "<bash-input>mysql -psecret</bash-input>", "<bash-stdout>secret</bash-stdout><bash-stderr></bash-stderr>",
    "\n<local-command-stdout>secret</local-command-stdout>", "<command-name>/x</command-name><command-args>secret</command-args>",
    "<system-reminder>secret</system-reminder>"])
def test_a_command_marked_as_typed_stays_too(tmp_path, words):
    for content in (words, [{"type": "text", "text": words}]):
        got = page(write(tmp_path / "s", typed(content), typed("what does <b> mean?")))
        assert "secret" not in json.dumps(got) and [e["kind"] for e in got["entries"]] == ["note", "user"]


def test_a_message_sent_while_it_worked(tmp_path):
    note = {"type": "queued_command", "commandMode": "prompt", "origin": {"kind": "human"},
            "prompt": [{"type": "text", "text": "wait"}, {"type": "image", "source": {"data": "AAAA"}}]}
    got = page(write(tmp_path / "s", {"type": "attachment", "timestamp": AT, "attachment": note}))
    assert [(e["kind"], e["text"]) for e in got["entries"]] == [("user", "wait"), ("note", "A picture")]


def test_a_summary_is_one_line(tmp_path):
    got = page(write(tmp_path / "s", typed("everything that was said", isCompactSummary=True)))
    assert texts(got) == ["The earlier part was summarised"]


def test_an_unknown_kind_is_counted_not_guessed(tmp_path):
    got = page(write(tmp_path / "s", {"type": "brand-new", "text": "x"}, "{broken", "[1]", said({"type": "new-block", "text": "y"})))
    assert got["entries"] == [] and got["left_out"] == 4


def test_scrolling_back_shows_every_entry_once(tmp_path):
    path = write(tmp_path / "s", *(said(f"message {i} " + "x" * (i * 37 % 900)) for i in range(500)))
    got = page(path)
    seen, pages = texts(got), 1
    while got["older"]:
        got = page(path, before=got["older"])
        assert len(got["entries"]) <= MAX_ENTRIES and len(json.dumps(got["entries"])) <= MAX_PAGE_BYTES + 200
        seen, pages = texts(got) + seen, pages + 1
    assert [s.split()[1] for s in seen] == [str(i) for i in range(500)] and pages > 10


def test_the_id_of_a_first_entry_is_a_place(tmp_path):
    # Devices build this place when they dropped their oldest entries (docs/device-api-v1.md).
    path = write(tmp_path / "s", *[said(f"a{i}", f"b{i}", f"c{i}") for i in range(10)])
    got = page(path)
    whole = [e["id"] for e in got["entries"]]
    for at, name in enumerate(whole):
        line, n = name.split(".")
        if n != "0":
            continue
        before = got["newest"][:got["newest"].index("-") + 1] + line
        assert [e["id"] for e in page(path, before=before)["entries"]] == whole[:at]


def test_one_line_never_fills_more_than_a_page(tmp_path):
    got = page(write(tmp_path / "s", said(*(f"{i} " + "\U0001f600" * 900 for i in range(60))), said(*"abc" * 20)))
    assert len(got["entries"]) == 40 and got["left_out"] == 20
    got = page(str(tmp_path / "s"), before=got["older"])
    assert 1 <= len(got["entries"]) < 10 and got["left_out"] == 60 - len(got["entries"]) and got["older"] is None


def test_only_what_is_new(tmp_path):
    path = write(tmp_path / "s", said("one", tool("t1")))
    newest = page(path)["newest"]
    assert page(path, after=newest)["entries"] == []
    with open(path, "a") as f:
        f.write(json.dumps(result("t1")) + "\n" + json.dumps(said("two")) + "\n")
    got = page(path, after=newest)
    assert texts(got) == ["two"] and got["finished"] == {"t1": True} and got["gap"] is False
    with open(path, "a") as f:
        f.writelines(json.dumps(said(f"n{i}")) + "\n" for i in range(100))
    got = page(path, after=newest)
    assert got["gap"] is True and texts(got)[-1] == "n99" and page(path, before=got["older"])["entries"]


def test_more_ended_calls_than_fit_are_reached_with_older(tmp_path):
    path = write(tmp_path / "s", said("start"))
    newest = page(path)["newest"]
    with open(path, "a") as f:
        f.writelines(json.dumps(result(f"t{i}")) + "\n" for i in range(100))
    got = page(path, after=newest)
    assert got["gap"] is True and len(got["finished"]) == MAX_ENTRIES
    seen, pages = dict(got["finished"]), 1
    while got["older"]:
        got, pages = page(path, before=got["older"]), pages + 1
        assert not set(seen) & set(got["finished"])
        seen.update(got["finished"])
    assert set(seen) == {f"t{i}" for i in range(100)} and pages == 3


def test_the_whole_page_stays_in_its_limit(tmp_path):
    long = [f"{i:02}" + "c" * 78 for i in range(60)]
    path = write(tmp_path / "s", *(said("a" * 4000) for _ in range(12)), *(result(c) for c in long[:MAX_ENTRIES]))
    got = page(path)
    assert len(json.dumps(got)) <= MAX_PAGE_BYTES and len(got["finished"]) == MAX_ENTRIES and got["entries"]
    many = {"type": "user", "timestamp": AT, "origin": {"kind": "human"}, "message": {"content": [
        *({"type": "tool_result", "tool_use_id": c} for c in long), *({"type": "text", "text": "b" * 4000} for _ in range(12))]}}
    got = page(write(tmp_path / "s", many))  # one line that alone is too much
    assert len(json.dumps(got)) <= MAX_PAGE_BYTES and len(got["finished"]) == MAX_ENTRIES and got["left_out"] > 20


def test_the_controller_refuses_a_page_that_is_too_big():
    entries = [{"id": f"{i}.0", "kind": "agent", "text": "a" * 4096} for i in range(9)]
    whole = {"entries": entries, "older": None, "newest": "1-1", "gap": False, "finished": {}, "left_out": 0}
    with pytest.raises(InvalidAnswer):
        parse_answer(json.dumps({"ask": "0" * 32, "page": whole}).encode())
    whole["entries"] = entries[:7]
    assert parse_answer(json.dumps({"ask": "0" * 32, "page": whole}).encode()).page


@pytest.mark.parametrize("kind", [[], {}, 5, None])
def test_a_type_that_is_no_word_is_counted(tmp_path, kind):
    got = page(write(tmp_path / "s", {"type": kind}, said({"type": kind, "text": "x"}), typed([{"type": kind}]), said("fine")))
    assert texts(got) == ["fine"] and got["left_out"] == 3


def test_a_block_of_empty_lines_costs_little(tmp_path):
    path = write(tmp_path / "s", said("first"), "\n" * 300_000, said("last"))
    begun = time.process_time()
    got = page(path)
    assert texts(got) == ["first", "last"] and time.process_time() - begun < 2
    assert got["entries"][0]["id"] == "0.0" and page(path, before=f"{got['newest'].split('-')[0]}-{got['entries'][1]['id'][:-2]}")


def test_a_half_written_last_line_waits(tmp_path):
    path = write(tmp_path / "s", said("whole"), json.dumps(said("half"))[:40], end="")
    got = page(path)
    assert texts(got) == ["whole"] and got["left_out"] == 0
    with open(path, "a") as f:
        f.write(json.dumps(said("half"))[40:] + "\n")
    assert texts(page(path, after=got["newest"])) == ["half"]


def test_a_place_of_another_file_or_in_a_line_is_refused(tmp_path):
    path, other = write(tmp_path / "s", said("a"), said("b")), write(tmp_path / "o", said("c"))
    inode = f"{os.stat(path).st_ino:x}"
    for place in (page(other)["newest"], f"{inode}-5", f"{inode}-99999", "../../etc/passwd", "", f"{inode}--1"):
        with pytest.raises(Moved):
            page(path, before=place)
    place = page(path)["newest"]
    os.replace(other, path)
    with pytest.raises(Moved):
        page(path, after=place)


def test_a_big_file_costs_little(tmp_path):
    path = str(tmp_path / "s")
    with open(path, "w") as f:
        f.write(json.dumps(said("the first")) + "\n")
        f.writelines([json.dumps(result("t", "y" * 1_000_000)) + "\n"] * 40)
        f.write('{"type":"user","x":"' + "z" * (MAX_LINE + 10) + '"}\n' + json.dumps(said("the last")) + "\n")
    tracemalloc.start()
    got = page(path)
    seen, pages = texts(got), 1
    left = got["left_out"]
    while got["older"]:
        got = page(path, before=got["older"])
        seen, pages, left = seen + texts(got), pages + 1, left + got["left_out"]
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert seen == ["the last", "the first"] and 3 <= pages <= 6 and left == 1  # the line that is too long
    assert peak < 30 * 1024 * 1024


def test_characters_that_steer_a_screen(tmp_path):
    got = page(write(tmp_path / "s", said("a\x1b[2Jb\u202ec\x9bd\n\te\ud800" + "f" * 9000)))
    entry = got["entries"][0]
    assert entry["text"].startswith("a[2Jbcd\n\tef") and entry["cut"] is True and len(entry["text"].encode()) <= 4096


def test_the_file_of_a_session(tmp_path):
    for bad in ("../x", "*", ID + "/..", ID.upper(), ""):
        with pytest.raises(CannotRead):
            claude.session_file(bad, str(tmp_path))
    one, two = (tmp_path / ".claude" / "projects" / d for d in ("a", "b"))
    one.mkdir(parents=True), two.mkdir()
    with pytest.raises(CannotRead):
        claude.session_file(ID, str(tmp_path))
    path = write(one / f"{ID}.jsonl", said("x"))
    assert claude.session_file(ID, str(tmp_path)) == path
    os.symlink(path, two / f"{ID}.jsonl")
    with pytest.raises(CannotRead):  # two: which one is it?
        claude.session_file(ID, str(tmp_path))
    with pytest.raises(CannotRead):
        page(str(two / f"{ID}.jsonl"))
    os.mkfifo(tmp_path / "pipe")
    with pytest.raises(CannotRead):
        page(str(tmp_path / "pipe"))


def test_a_result_that_is_too_long_to_read_is_not_an_unfinished_step(tmp_path):
    path = write(tmp_path / "s", said(tool("t1", command="make")), result("t1", "x" * (MAX_LINE + 256 * 1024)))
    got = step(path, page(path)["entries"][0])
    assert got["output"] is None and got["unread"] is True


def test_a_step_without_a_result_is_not_unread(tmp_path):
    path = write(tmp_path / "s", said(tool("t1", command="sleep 9")), typed("still waiting"))
    got = step(path, page(path)["entries"][0])
    assert got["output"] is None and got["unread"] is False


def test_a_too_long_line_of_something_else_does_not_hide_the_result(tmp_path):
    path = write(tmp_path / "s", said(tool("t1", command="make"), tool("t2", command="other")),
                 result("t2", "y" * (MAX_LINE + 256 * 1024)), result("t1", "done"))
    got = step(path, page(path)["entries"][0])
    assert got["output"] == "done" and got["unread"] is False


def test_left_out_counts_the_bytes_that_are_really_missing(tmp_path):
    words = "\u20ac" * 5000
    path = write(tmp_path / "s", said(tool("t1", command="make")), result("t1", words))
    got = step(path, page(path)["entries"][0])
    assert got["left_out"] == 2715
    assert got["left_out"] == len(words.encode()) - len(got["output"].encode()) - len(got["output_end"].encode())


def test_left_out_of_plain_ascii(tmp_path):
    words = "a" * (MAX_OUTPUT + 100)
    path = write(tmp_path / "s", said(tool("t1", command="make")), result("t1", words))
    assert step(path, page(path)["entries"][0])["left_out"] == 100


def test_an_output_that_fits_leaves_nothing_out(tmp_path):
    path = write(tmp_path / "s", said(tool("t1", command="make")), result("t1", "short output"))
    got = step(path, page(path)["entries"][0])
    assert got["output"] == "short output" and got["left_out"] == 0


def test_a_result_beyond_the_scan_limit_is_not_an_unfinished_step(tmp_path, monkeypatch):
    path = write(tmp_path / "s", said(tool("t1", command="make")), *[typed("z" * 1000)] * 8, result("t1", "done"))
    entry = page(path)["entries"][0]
    assert step(path, entry)["output"] == "done"
    monkeypatch.setattr(read_session, "MAX_SCAN", 4096)
    got = step(path, entry)
    assert got["output"] is None and got["unread"] is True
