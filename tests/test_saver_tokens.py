"""The screensaver's own key (tsk-ygd2aw): in memory, hashed, short, four per account."""
from __future__ import annotations

import hashlib

import pytest

NODE = "worker:taosdesktop:0123456789abcdef"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _store(clock=None):
    from tinyagentos.saver_tokens import SaverTokenStore

    return SaverTokenStore(clock=clock or Clock())


def _mint(store, uid: int = 1000, user: str = "u1", node: str = NODE):
    return store.mint(user_id=user, node_did=node, local_uid=uid)


def test_a_key_is_prefixed_random_and_only_its_hash_is_kept():
    store = _store()
    key, grant = _mint(store)
    assert key.startswith("tsaver_") and len(key) >= len("tsaver_") + 43
    assert _mint(store)[0] != key
    assert store.resolve(key) == grant
    assert (grant.user_id, grant.node_did, grant.local_uid) == ("u1", NODE, 1000)
    assert grant.key_hash == hashlib.sha256(key.encode()).hexdigest()
    assert key not in repr(vars(store)) and key[7:] not in repr(vars(store))


@pytest.mark.parametrize("bad", ["", None, "tsaver_", "tsaver_nobody", "tcast_x", "Bearer x", "tsaver_\udcff"])
def test_what_is_no_live_key_gets_nothing(bad):
    store = _store()
    _mint(store)
    assert store.resolve(bad) is None


def test_a_key_ends_after_one_hour_and_is_not_renewed():
    clock = Clock()
    store = _store(clock)
    key, grant = _mint(store)
    assert grant.expires_at == clock.now + 3600
    clock.now += 3599
    assert store.resolve(key) is not None
    clock.now += 1
    assert store.resolve(key) is None
    assert not hasattr(store, "refresh")


def test_the_fifth_key_of_one_account_ends_the_oldest_only():
    store = _store()
    keys = [_mint(store)[0] for _ in range(4)]
    others = [_mint(store, uid=1001)[0], _mint(store, node="worker:phone:ffffffffffffffff")[0]]
    assert all(store.resolve(k) for k in keys + others)
    fifth = _mint(store)[0]
    assert store.resolve(keys[0]) is None
    assert all(store.resolve(k) for k in keys[1:] + [fifth] + others)


def test_removing_a_person_ends_their_keys():
    store = _store()
    mine, theirs = _mint(store)[0], _mint(store, uid=1001, user="u2")[0]
    assert store.revoke_for_user("u1") == 1
    assert store.resolve(mine) is None and store.resolve(theirs) is not None


def test_two_requests_a_second_for_each_key():
    clock = Clock()
    store = _store(clock)
    one, two = _mint(store)[1], _mint(store)[1]
    assert store.allow(one) and store.allow(one)
    assert not store.allow(one)
    assert store.allow(two)
    clock.now += 1.01
    assert store.allow(one)


def test_the_ids_behind_a_lock_change_with_the_lock_and_the_process():
    store = _store()
    a = store.hidden_id("a" * 32, "agent:ann")
    assert len(a) == 16 and int(a, 16) >= 0 and "ann" not in a
    assert store.hidden_id("a" * 32, "agent:ann") == a
    assert store.hidden_id("b" * 32, "agent:ann") != a
    assert _store().hidden_id("a" * 32, "agent:ann") != a
