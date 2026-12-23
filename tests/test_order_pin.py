"""The PIN a person types on a device to allow something risky."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos import order_pin
from tinyagentos.order_pin import OrderPinStore

URL = "/api/order-pin"


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(order_pin, "_clock", c)
    return c


@pytest_asyncio.fixture
async def store(tmp_path, clock):
    s = OrderPinStore(tmp_path / "pin.db")
    await s.init()
    yield s
    await s.close()


@pytest.mark.asyncio
async def test_right_and_wrong(store):
    assert (await store.check("u", "4071")).reason == "not_set"
    await store.set_pin("u", "4071")
    assert (await store.check("u", "4071")).ok
    r = await store.check("u", "4072")
    assert (r.ok, r.reason, r.left) == (False, "wrong", 9)


@pytest.mark.asyncio
async def test_five_wrong_pause_even_for_the_right_one(store, clock):
    await store.set_pin("u", "4071")
    for _ in range(5):
        r = await store.check("u", "0002")
    assert r.reason == "wrong" and r.wait_s == 60
    r = await store.check("u", "4071")
    assert (r.ok, r.reason, r.wait_s) == (False, "wait", 60)
    clock.t += 61
    assert (await store.check("u", "4071")).ok
    assert (await store.check("u", "0002")).left == 9  # counted from the start again


@pytest.mark.asyncio
async def test_a_try_during_a_pause_is_not_counted_and_the_pause_grows(store, clock):
    await store.set_pin("u", "4071")
    waits = []
    for _ in range(9):
        r = await store.check("u", "0002")
        waits.append(r.wait_s)
        assert (await store.check("u", "0002")).reason == ("wait" if r.wait_s else "wrong") or r.left > 5
        clock.t += r.wait_s + 1
        if len(waits) >= 5 and r.left == 1:
            break
    grown = [w for w in waits if w]
    assert grown == sorted(grown) and len(set(grown)) == len(grown)


@pytest.mark.asyncio
async def test_ten_wrong_is_off_until_opened(store, clock):
    await store.set_pin("u", "4071")
    seen = []
    for _ in range(10):
        r = await store.check("u", "0002")
        seen.append(r.reason)
        clock.t += r.wait_s + 1
    assert seen == ["wrong"] * 9 + ["off"] and r.just_off
    clock.t += 10 * 86400
    r = await store.check("u", "4071")
    assert (r.ok, r.reason, r.just_off) == (False, "off", False)
    await store.unlock("u")
    assert (await store.check("u", "4071")).ok


@pytest.mark.asyncio
async def test_many_at_once_get_no_extra_tries(store, monkeypatch):
    await store.set_pin("u", "4071")
    compared = []
    real = order_pin.verify_password
    monkeypatch.setattr(order_pin, "verify_password", lambda p, h: compared.append(p) or real(p, h))
    await asyncio.gather(*(store.check("u", f"{n:04d}") for n in range(40)))
    assert len(compared) == 5


@pytest.mark.asyncio
async def test_counted_before_comparing_and_kept_over_a_restart(tmp_path, clock, monkeypatch):
    s = OrderPinStore(tmp_path / "pin.db")
    await s.init()
    await s.set_pin("u", "4071")

    def dies(*_):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(order_pin, "_compare", dies)
        with pytest.raises(KeyboardInterrupt):
            await s.check("u", "0002")
    await s.close()
    s = OrderPinStore(tmp_path / "pin.db")
    await s.init()
    assert (await s.check("u", "0002")).left == 8
    await s.close()


@pytest.mark.asyncio
async def test_a_clock_set_back_does_not_lock_for_years(store, clock):
    await store.set_pin("u", "4071")
    for _ in range(5):
        await store.check("u", "0002")
    clock.t -= 365 * 86400
    assert (await store.check("u", "4071")).wait_s == 60
    clock.t += 30
    assert (await store.state("u"))["wait_s"] == 30
    clock.t += 31
    assert (await store.check("u", "4071")).ok


@pytest.mark.asyncio
async def test_looking_at_the_page_starts_no_new_pause(store, clock):
    await store.set_pin("u", "4071")
    for _ in range(5):
        await store.check("u", "0002")
    clock.t -= 365 * 86400
    assert (await store.state("u"))["wait_s"] == 60
    clock.t += 61
    assert (await store.state("u"))["wait_s"] == 0


@pytest.mark.asyncio
async def test_a_new_pin_during_a_comparison_wins(store, monkeypatch):
    await store.set_pin("u", "4071")
    real = order_pin._compare

    async def slow(pin, hashed):
        ok = await real(pin, hashed)
        await store.set_pin("u", "9315")
        return ok

    monkeypatch.setattr(order_pin, "_compare", slow)
    assert not (await store.check("u", "4071")).ok


@pytest.mark.asyncio
async def test_people_do_not_share_a_counter(store):
    await store.set_pin("a", "4071")
    await store.set_pin("b", "4071")
    for _ in range(5):
        await store.check("a", "0002")
    assert (await store.check("b", "4071")).ok


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["", "407", "40711", "40a1", "٤٠٧١", " 407", "4071\n", "1234", "0000", "4321"])
async def test_pins_that_are_refused(store, bad):
    with pytest.raises(ValueError):
        await store.set_pin("u", bad)
    await store.set_pin("u", "4071")
    before = (await store.state("u"))["left"]
    if len(bad) != 4 or not (bad.isascii() and bad.isdigit()):
        assert (await store.check("u", bad)).reason == "invalid"
        assert (await store.state("u"))["left"] == before  # a broken request is no try


@pytest.mark.asyncio
async def test_not_readable_in_the_file(tmp_path, clock):
    s = OrderPinStore(tmp_path / "pin.db")
    await s.init()
    await s.set_pin("u", "4071")
    rows = await (await s._db.execute("SELECT * FROM order_pins")).fetchall()
    await s.close()
    assert "$argon2id$" in str(tuple(rows[0]))
    assert "4071" not in [str(v) for v in tuple(rows[0])]


# -- routes -----------------------------------------------------------------


@pytest_asyncio.fixture
async def opened(client, app):
    await app.state.order_pin_store.init()
    yield client
    await app.state.order_pin_store.close()


def _client(app, **kw):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver:6969", **kw)


@pytest.mark.asyncio
async def test_the_owner_sets_opens_and_removes(opened, app):
    assert (await opened.get(URL)).json() == {"set": False, "off": False, "wait_s": 0, "left": 10}
    assert (await opened.put(URL, json={"pin": "1234"})).status_code == 422
    r = await opened.put(URL, json={"pin": "4071"})
    assert r.status_code == 200 and "4071" not in r.text and r.json()["set"]
    uid = app.state.auth.find_user("admin")["id"]
    store = app.state.order_pin_store
    for _ in range(3):
        await store.check(uid, "0002")
    assert (await opened.get(URL)).json()["left"] == 7
    assert (await opened.post(URL + "/unlock")).json()["left"] == 10
    assert (await opened.delete(URL)).json()["set"] is False
    assert (await store.check(uid, "4071")).reason == "not_set"


@pytest.mark.asyncio
async def test_nobody_else_can_set_it(opened, app):
    uid = app.state.auth.find_user("admin")["id"]
    device = await app.state.device_store.register(user_id=uid, platform="ios")
    token = app.state.auth.get_local_token()
    for bearer in (None, device["scoped_token"], token):
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
        async with _client(app, headers=headers) as c:
            for call in (c.get(URL), c.put(URL, json={"pin": "4071"}), c.post(URL + "/unlock"), c.delete(URL)):
                assert (await call).status_code in (401, 403)
    assert (await opened.get(URL)).json()["set"] is False


@pytest.mark.asyncio
async def test_it_is_not_the_sign_in_pin(opened, app):
    await opened.put(URL, json={"pin": "4071"})
    assert not app.state.auth.has_pin("admin")
    uid = app.state.auth.find_user("admin")["id"]
    for _ in range(12):
        await app.state.order_pin_store.check(uid, "0002")
    async with _client(app, event_hooks=csrf_event_hooks()) as c:
        r = await c.post("/auth/login", json={"username": "admin", "password": "testpass123"})
        assert r.status_code != 429


@pytest.mark.asyncio
async def test_what_was_typed_never_comes_back(opened):
    for body in ('{"pin": 4071}', '{"pin": ["4071"]}', '{"pin": "4071", "x": 1}', '{"pin": "4071"', '"4071"', '{"4071": 1}',
                 '{"pin": "40711"}', '{"pin": "4071 "}', '{"pin": "4071", "pin": 4071}', "4071",
                 '{"pin": "' + "4071" * 5000 + '"}', "\ud800"):
        r = await opened.put(URL, content=body.encode("utf-8", "surrogatepass"), headers={"Content-Type": "application/json"})
        assert r.status_code == 422 and "407" not in r.text, (body[:40], r.text)
    assert (await opened.get(URL)).json()["set"] is False


async def _told(app, uid):
    notes = await app.state.notifications.list(user_id=uid)
    mine = [n for n in notes if "PIN" in n["title"]]
    assert "4071" not in str(mine) and "0002" not in str(mine)
    return sorted(n["title"] for n in mine), str(mine)


@pytest.mark.asyncio
async def test_the_owner_is_told_at_the_first_pause_and_when_it_goes_off(opened, app, clock):
    uid = app.state.auth.find_user("admin")["id"]
    await app.state.order_pin_store.set_pin(uid, "4071")
    for n in range(12):
        r = await order_pin.check_for(app.state, uid, "0002", "Slate in the kitchen")
        clock.t += r.wait_s + 1
        titles, text = await _told(app, uid)
        assert len(titles) == (0 if n < 4 else 1 if n < 9 else 2), n
    assert titles == ["Wrong device PIN typed", "Your device PIN is switched off"]
    assert text.count("Slate in the kitchen") == 2


@pytest.mark.asyncio
async def test_a_few_tries_between_two_uses_are_noticed(opened, app, clock):
    """Four wrong, then the owner's right one, again and again: no pause ever comes."""
    uid = app.state.auth.find_user("admin")["id"]
    store = app.state.order_pin_store
    await store.set_pin(uid, "4071")
    wrong = 0
    for _ in range(4):
        for _ in range(4):
            assert (await order_pin.check_for(app.state, uid, "0002", "Slate")).reason == "wrong"
            wrong += 1
            assert (await _told(app, uid))[0] == ([] if wrong < 5 else ["Wrong device PIN typed"])
        assert (await order_pin.check_for(app.state, uid, "4071", "Slate")).ok
        clock.t += 86400
    for _ in range(4):
        r = await order_pin.check_for(app.state, uid, "0002", "Slate")
    assert r.reason == "off" and r.just_off and (await store.state(uid))["off"]
    assert (await order_pin.check_for(app.state, uid, "4071", "Slate")).reason == "off"
    assert (await _told(app, uid))[0] == ["Wrong device PIN typed", "Your device PIN is switched off"]
    await store.unlock(uid)
    assert (await store.check(uid, "4071")).ok and (await store.state(uid))["left"] == 10


@pytest.mark.asyncio
async def test_the_owner_is_told_of_every_change(opened, app):
    uid = app.state.auth.find_user("admin")["id"]
    await opened.put(URL, json={"pin": "4071"})
    assert (await _told(app, uid))[0] == ["Device PIN set"]
    await opened.put(URL, json={"pin": "9315"})
    assert (await opened.put(URL, json={"pin": "1234"})).status_code == 422
    await opened.post(URL + "/unlock")
    await opened.delete(URL)
    await opened.delete(URL)  # nothing there any more, nothing to tell
    assert (await _told(app, uid))[0] == ["Device PIN changed", "Device PIN opened again", "Device PIN removed", "Device PIN set"]


@pytest.mark.asyncio
async def test_a_removed_person_leaves_no_pin(opened, app):
    auth = app.state.auth
    auth.add_user_invite("guest", "admin")
    guest = auth.find_user("guest")["id"]
    await app.state.coding_live_store.init()
    try:
        await app.state.order_pin_store.set_pin(guest, "4071")
        r = await opened.delete("/auth/users/guest")
        assert r.status_code == 200, r.text
        assert (await app.state.order_pin_store.state(guest))["set"] is False
    finally:
        await app.state.coding_live_store.close()


@pytest.mark.asyncio
async def test_old_mistakes_are_forgotten_after_thirty_days(store, clock):
    await store.set_pin("u", "4071")
    for _ in range(10):
        for _ in range(3):
            assert (await store.check("u", "0002")).reason == "wrong"
        assert (await store.check("u", "4071")).ok
        clock.t += 5.1 * 86400  # never more than 18 in thirty days


@pytest.mark.asyncio
async def test_a_clock_set_back_forgets_no_mistakes(store, clock):
    await store.set_pin("u", "4071")
    for _ in range(4):
        for _ in range(4):
            await store.check("u", "0002")
        await store.check("u", "4071")
        clock.t -= 365 * 86400
    assert (await store.state("u"))["left"] == 4


@pytest.mark.asyncio
async def test_removing_the_pin_leaves_nothing_behind(store):
    await store.set_pin("u", "4071")
    await store.check("u", "0002")
    await store.remove("u")
    for table in ("order_pins", "order_pin_mistakes"):
        assert await (await store._db.execute(f"SELECT * FROM {table}")).fetchall() == []
