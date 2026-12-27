"""The tokens a second a screensaver is told (tsk-mkyz5b): read from the
counters of the hub's own model servers, never from a server elsewhere."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from helpers.saver_rig import LOCK, full, saver_rig  # noqa: F401
from tinyagentos.activity import tokens
from tinyagentos.activity.tokens import TokenRate, count, counter_url

HOME = "http://192.168.1.20:30180/v1"
STRATA = {"name": "strata", "type": "openai-compatible", "url": HOME}


def body(total, live=0, state="generating", since=1.5):
    return {"totals": {"since": since, "output_tokens": total}, "live": {"state": state, "generated": live}}


class Servers:
    """Model servers by address; a value is a body, a status or an error."""

    def __init__(self, **by_url):
        self.now, self.asked, self.answers = 100.0, [], by_url
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self._answer))
        self.counter = TokenRate(clock=lambda: self.now)

    def _answer(self, request):
        self.asked.append(request)
        said = self.answers.get(request.url.host, 404)
        if isinstance(said, Exception):
            raise said
        if isinstance(said, httpx.Response):
            return said
        return httpx.Response(said) if isinstance(said, int) else httpx.Response(200, json=said)

    async def ask(self, *backends, after=2.0):
        """What is told, once the reading that this question starts is in."""
        self.now += after
        self.counter.rate(list(backends or [STRATA]), self.client)
        if self.counter._task is not None:
            await self.counter._task
        return self.counter.rate(list(backends or [STRATA]), self.client)


@pytest.fixture
def servers():
    return Servers()


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:30180", "http://localhost:30180/", HOME, "http://10.0.0.4:8000/v1/", "http://100.101.102.103:30180",
    "http://[fd7a:115c:a1e0::5]:30180", "http://strata:30180", "http://box.local:1", "https://box.tail.ts.net/v1",
])
def test_a_server_at_home_is_asked_beside_its_v1(url):
    found = counter_url({"type": "openai-compatible", "url": url})
    assert found and found.endswith("/metrics") and "/v1" not in found and "//metrics" not in found


@pytest.mark.parametrize("backend", [
    {"type": "openai-compatible", "url": "https://api.example.com/v1"},
    {"type": "openai-compatible", "url": "http://8.8.8.8:80"},
    {"type": "openai-compatible", "url": "http://169.254.169.254/"},
    {"type": "openai-compatible", "url": "http://0.0.0.0:80"},
    {"type": "openai-compatible", "url": "http://me:secret@192.168.1.20:80"},
    {"type": "openai-compatible", "url": "http://192.168.1.20:notaport"},
    {"type": "openai-compatible", "url": "file:///etc/passwd"},
    {"type": "openai-compatible", "url": "http://134744072:8000/v1"},
    {"type": "openai-compatible", "url": "http://0x08080808/v1"},
    {"type": "openai-compatible"},
    {"type": "openai-compatible", "url": HOME, "enabled": False},
    {"type": "anthropic", "url": HOME},
    {"type": "sd-cpp", "url": HOME},
])
def test_nothing_else_is_asked(backend):
    assert counter_url(backend) is None


@pytest.mark.parametrize("said", [
    None, [], "x", {}, {"totals": 5}, {"totals": {}}, {"totals": {"since": 1, "output_tokens": "9"}},
    {"totals": {"since": 1, "output_tokens": True}}, {"totals": {"since": 1, "output_tokens": -1}},
    {"totals": {"output_tokens": 9}}, {"totals": {"since": None, "output_tokens": 9}},
])
def test_no_count_out_of_another_answer(said):
    assert count(said) is None


def test_what_is_being_written_counts_only_while_it_is_written():
    assert count(body(100, 7)) == (1.5, 107)
    assert count(body(100, 7, state="idle")) == (1.5, 100)
    assert count({"totals": {"since": 3, "output_tokens": 100}, "live": None}) == (3, 100)


def test_one_server_has_one_address_however_it_is_written():
    ways = ("http://STRATA:80/v1", "http://strata/v1/", "http://strata.:80", "http://Strata")
    assert {counter_url({"type": "vllm", "url": u}) for u in ways} == {"http://strata/metrics"}
    assert counter_url({"type": "vllm", "url": "http://[FD7A:115C:A1E0::5]:81/v1"}) == "http://[fd7a:115c:a1e0::5]:81/metrics"


@pytest.mark.asyncio
async def test_the_rate_is_the_difference_over_the_time(servers):
    servers.answers["192.168.1.20"] = body(1000, 0)
    assert await servers.ask() is None  # one reading is no rate
    servers.answers["192.168.1.20"] = body(1000, 420)
    assert await servers.ask() == 210.0
    assert await servers.ask() == 0.0  # the counter is there, nothing is written
    [first, *_] = servers.asked
    assert str(first.url) == "http://192.168.1.20:30180/metrics" and "authorization" not in first.headers


@pytest.mark.asyncio
async def test_the_end_of_an_answer_does_not_count_it_twice(servers):
    servers.answers["192.168.1.20"] = body(1000, 800)
    await servers.ask()
    servers.answers["192.168.1.20"] = body(1000, 0, state="idle")  # not in the total yet
    assert await servers.ask() == 0.0
    servers.answers["192.168.1.20"] = body(1900, 0, state="idle")
    assert await servers.ask() == 50.0


@pytest.mark.asyncio
async def test_a_server_that_started_anew_counts_from_its_new_beginning(servers):
    servers.answers["192.168.1.20"] = body(5000)
    await servers.ask()
    servers.answers["192.168.1.20"] = body(90000, since=2.5)
    assert await servers.ask() is None
    servers.answers["192.168.1.20"] = body(90100, since=2.5)
    assert await servers.ask() == 50.0


@pytest.mark.asyncio
async def test_a_long_pause_is_a_new_start(servers):
    servers.answers["192.168.1.20"] = body(1000)
    await servers.ask()
    servers.answers["192.168.1.20"] = body(9000)
    assert await servers.ask(after=600) is None


@pytest.mark.asyncio
async def test_servers_are_added_up_and_one_that_is_gone_leaves(servers):
    other = {"type": "llama-cpp", "url": "http://127.0.0.1:9"}
    servers.answers.update({"192.168.1.20": body(0), "127.0.0.1": body(0)})
    await servers.ask(STRATA, other)
    servers.answers.update({"192.168.1.20": body(200), "127.0.0.1": body(20)})
    assert await servers.ask(STRATA, other) == 110.0
    assert await servers.ask(other) == 0.0
    servers.answers["127.0.0.1"] = httpx.ConnectError("away")
    for _ in range(6):
        told = await servers.ask(other)
    assert told is None


@pytest.mark.asyncio
@pytest.mark.parametrize("said", [404, 500, httpx.ConnectError("away"), httpx.Response(200, text="# HELP x\nx 1"),
                                  httpx.Response(302, headers={"location": "http://8.8.8.8/metrics"})])
async def test_a_server_without_a_counter_is_left_alone_for_a_minute(servers, said):
    servers.answers["192.168.1.20"] = said
    for _ in range(20):
        assert await servers.ask() is None
    assert len(servers.asked) == 1
    await servers.ask(after=tokens.NO_COUNTER)
    assert len(servers.asked) == 2
    assert {r.url.host for r in servers.asked} == {"192.168.1.20"}


@pytest.mark.asyncio
async def test_a_server_that_never_finishes_does_not_stop_the_others(monkeypatch):
    monkeypatch.setattr(tokens, "_TIMEOUT", 0.05)

    async def answer(request):
        if request.url.host == "127.0.0.1":
            await asyncio.sleep(30)
        return httpx.Response(200, json=body(next(totals)))

    totals, servers = iter((0, 100)), Servers()
    servers.client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    slow = {"type": "vllm", "url": "http://127.0.0.1:9"}
    await asyncio.wait_for(servers.ask(STRATA, slow), 5)
    assert await asyncio.wait_for(servers.ask(STRATA, slow), 5) == 50.0


@pytest.mark.asyncio
async def test_many_screens_make_one_reading(servers):
    servers.answers["192.168.1.20"] = body(0)
    await servers.ask()
    for _ in range(10):
        await servers.ask(after=0.1)
    assert len(servers.asked) == 1


# ---- in the answer of the hub ------------------------------------------------


async def _told(rig, token, **params):
    """The answer after two readings of a counter that moved 300 in two seconds."""
    servers = Servers(**{"192.168.1.20": body(1000)})
    rig.state.token_rate, rig.state.http_client = servers.counter, servers.client
    rig.state.config.backends = [STRATA]
    await rig.news(token, **params)
    if servers.counter._task is not None:
        await servers.counter._task
    servers.now += 2
    servers.answers["192.168.1.20"] = body(1300)
    await rig.news(token, **params)
    if servers.counter._task is not None:
        await servers.counter._task
    return (await rig.news(token, **params)).json(), servers


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", ["0", "1"])
async def test_the_admin_is_told_at_level_all(rig, locked):
    await full(rig)
    told, _ = await _told(rig, rig.token, locked=locked, lock=LOCK)
    assert told["level"] == "all" and told["tokens"] == {"rate": 150.0}


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["names", "none"])
async def test_the_other_levels_say_nothing_and_ask_nobody(rig, level):
    await full(rig)
    await rig.set(open_level=level)
    told, servers = await _told(rig, rig.token)
    assert told["level"] == level and "tokens" not in told and servers.asked == []


@pytest.mark.asyncio
async def test_another_person_is_not_told(rig, monkeypatch):
    await full(rig)
    known = rig.state.auth.get_user_by_id
    monkeypatch.setattr(rig.state.auth, "get_user_by_id", lambda uid: {**known(uid), "is_admin": False})
    told, servers = await _told(rig, rig.token)
    assert told["level"] == "all" and "tokens" not in told and servers.asked == []
