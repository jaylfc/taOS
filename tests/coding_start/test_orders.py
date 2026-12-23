"""A place carries out an order once, soon, and only if it understands all of it."""
from __future__ import annotations

import json
import os

import pytest

from tinyagentos.coding_start import orders
from tinyagentos.coding_start.orders import Book, Limits, NotAccepted, read_order

NOW = 1_800_000_000
START = {"purpose": "session-start", "kind": "start", "id": "a" * 32, "place": "p1", "owner": "u1", "device": "d1",
         "device_name": "Slate", "issued": NOW, "root": "home", "path": "code/app", "tool": "claude-code", "mode": "ask", "trust": False, "trusts": ""}
END = {k: START[k] for k in ("purpose", "id", "place", "owner", "device", "device_name", "issued")} | {"kind": "end", "run": "b" * 32}


def signed(order, good=True):
    return json.dumps(order), "good" if good else "bad"


def read(order, *, place="p1", owner="u1", now=NOW, good=True):
    body, signature = signed(order, good)
    return read_order(body, signature, verify=lambda data, sig: sig == "good" and data == orders.PREFIX + body.encode(),
                      place=place, owner=owner, now=now)


def without(order, key):
    return {k: v for k, v in order.items() if k != key}


def test_a_good_one():
    assert read(START) == START
    assert read(END) == END


@pytest.mark.parametrize("ref", ["-Ab3_x9-Qw0", "_Ab3-x9_Qw0", "--", "7"])
def test_ids_as_taos_makes_them(ref):
    """token_urlsafe() begins with - or _ about three times in a hundred."""
    order = {**START, "owner": ref, "place": ref, "device": ref}
    assert read(order, owner=ref, place=ref) == order


@pytest.mark.parametrize("bad", [
    {**START, "prompt": "hello"}, {**START, "args": []}, {**END, "force": True}, {**START, "kind": "type"},
    {**START, "purpose": "collector-list"}, {**START, "trust": 1}, {**START, "trust": "true"}, {**START, "issued": True},
    {**START, "issued": float(NOW)}, {**START, "issued": str(NOW)}, {**START, "id": "A" * 32}, {**START, "id": "a" * 31},
    {**START, "id": "a" * 32 + "\n"}, {**START, "path": 3}, {**START, "path": "x" * 5000}, {**START, "tool": "../x"},
    {**START, "mode": "--yolo"}, {**START, "device_name": "a\nb"}, {**START, "device_name": "x" * 65},
    {**START, "trust": True}, {**START, "trusts": "code/app"},
    {**END, "run": "1;2"}, {**END, "run": ""}, *(without(START, k) for k in START), *(without(END, k) for k in END)])
def test_anything_odd_is_refused(bad):
    with pytest.raises(NotAccepted):
        read(bad)


@pytest.mark.parametrize("body", ["", "[]", "null", "{", '{"a": NaN}', json.dumps(START)[:-1] + ', "mode": "no-checks"}', "[" * 100000,
                                  json.dumps({**START, "path": "x" * 70000})])
def test_text_that_is_no_order(body):
    with pytest.raises(NotAccepted):
        read_order(body, "good", verify=lambda *_: True, place="p1", owner="u1", now=NOW)


def test_the_signature_comes_first():
    with pytest.raises(NotAccepted, match="signature"):
        read({"nonsense": 1}, good=False)

    def broken(*_):
        raise ValueError("no key")

    with pytest.raises(NotAccepted, match="signature"):
        read_order(json.dumps(START), "good", verify=broken, place="p1", owner="u1", now=NOW)


def test_another_place_or_owner():
    for kw in ({"place": "p2"}, {"owner": "u2"}, {"owner": ""}, {"place": ""}):
        with pytest.raises(NotAccepted):
            read(START, **kw)
    with pytest.raises(NotAccepted):  # no owner never matches no owner
        read({**START, "owner": ""}, owner="")


@pytest.mark.parametrize("age,ok", [(0, True), (60, True), (61, False), (-60, True), (-61, False)])
def test_sixty_seconds_each_way(age, ok):
    if ok:
        read(START, now=NOW + age)
    else:
        with pytest.raises(NotAccepted, match="clock|old"):
            read(START, now=NOW + age)


# -- the book of orders ------------------------------------------------------


@pytest.fixture
def book(tmp_path):
    return Book(tmp_path / "book.json", Limits())


def order(n, **kw):
    return {**START, "id": f"{n:032x}", **kw}


def test_every_order_once_also_after_a_restart(book, tmp_path):
    book.claim(order(1), NOW)
    with pytest.raises(NotAccepted, match="twice"):
        book.claim(order(1), NOW)
    with pytest.raises(NotAccepted, match="twice"):
        Book(tmp_path / "book.json", Limits()).claim(order(1), NOW + 5)
    assert (tmp_path / "book.json").stat().st_mode & 0o777 == 0o600


def test_older_than_the_newest(book):
    book.claim(order(1, issued=NOW), NOW)
    book.claim(order(2, issued=NOW - 60), NOW)
    with pytest.raises(NotAccepted, match="old"):
        book.claim(order(3, issued=NOW - 61), NOW - 61)  # the clock of the place was set back


RISKY = {"mode": "no-checks"}


def test_limits_per_hour(book):
    """Which modes are risky is in the catalogue, nobody tells the book."""
    for n in range(3):
        book.claim(order(n, issued=NOW, **RISKY), NOW)
    with pytest.raises(NotAccepted, match="limit"):
        book.claim(order(9, **RISKY), NOW)
    book.claim(order(10), NOW)  # careful ones still start
    book.claim(order(11, issued=NOW + 3601, **RISKY), NOW + 3601)


def test_a_mode_nobody_knows_is_not_started(book):
    for kw in ({"mode": "yolo"}, {"tool": "codex"}):
        with pytest.raises(NotAccepted, match="offered"):
            book.claim(order(1, **kw), NOW)


def test_a_clock_that_was_far_ahead_says_the_way_out(book, tmp_path):
    book.claim(order(1, issued=NOW + 10**8), NOW + 10**8)
    with pytest.raises(NotAccepted, match="clock.*book.json"):
        book.claim(order(2), NOW)


def test_a_held_lock_does_not_hang_for_ever(book, tmp_path, monkeypatch):
    import fcntl
    monkeypatch.setattr(orders, "LOCK_WAIT_S", 0.2)
    with open(tmp_path / "book.json.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        with pytest.raises(NotAccepted, match="book"):
            book.claim(order(1), NOW)


def test_new_trusts_have_their_own_limit(book):
    for n in range(5):
        book.claim(order(n, trust=True), NOW)
    with pytest.raises(NotAccepted, match="limit"):
        book.claim(order(9, trust=True), NOW)
    book.claim(order(10), NOW)


def test_ending_always_works(book):
    for n in range(5):
        book.claim(order(n, trust=True), NOW)
    for n in range(100, 160):
        book.claim({**END, "id": f"{n:032x}"}, NOW)


def test_a_refused_order_is_used_up_too(book):
    for n in range(5):
        book.claim(order(n, trust=True), NOW)
    with pytest.raises(NotAccepted, match="limit"):
        book.claim(order(9, trust=True), NOW)
    with pytest.raises(NotAccepted, match="twice"):
        book.claim(order(9, trust=True), NOW + 1)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"newest": "x", "orders": []}', '{"newest": 1, "orders": [[1]]}'])
def test_a_broken_book_stops_everything(book, tmp_path, content):
    (tmp_path / "book.json").write_text(content)
    with pytest.raises(NotAccepted, match="book"):
        book.claim(order(1), NOW)
    assert (tmp_path / "book.json").read_text() == content


def test_no_room_to_write_means_no_start(book, tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root writes everywhere")
    tmp_path.chmod(0o500)
    try:
        with pytest.raises(NotAccepted, match="book"):
            book.claim(order(1), NOW)
    finally:
        tmp_path.chmod(0o700)


def test_the_book_stays_small_but_forgets_nothing_that_counts(book, tmp_path):
    for n in range(50):
        book.claim(order(n, issued=NOW + n), NOW + n)
    book.claim(order(99, issued=NOW + 9000), NOW + 9000)
    assert len(json.loads((tmp_path / "book.json").read_text())["orders"]) == 1
    with pytest.raises(NotAccepted, match="old"):
        book.claim(order(1, issued=NOW + 1), NOW + 1)


def test_a_clock_set_back_does_not_free_the_limits(book):
    for n in range(3):
        book.claim(order(n, issued=NOW, **RISKY), NOW)
    with pytest.raises(NotAccepted, match="limit"):
        book.claim(order(9, issued=NOW - 30, **RISKY), NOW - 30)


def test_two_at_once_cannot_share_a_place(tmp_path):
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(4) as pool:
        got = pool.starmap(_claim, [(str(tmp_path / "b.json"), n) for n in range(12)])
    assert sorted(got) == ["limit"] * 9 + ["ok"] * 3


def _claim(path, n):
    try:
        Book(path, Limits()).claim(order(n, **RISKY), NOW)
        return "ok"
    except NotAccepted as exc:
        return "limit" if "limit" in str(exc) else str(exc)
