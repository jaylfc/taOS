"""tsk-ar5prv: alerts for everyone also reach registered phones.

RED-FIRST against origin/dev (b47699bc6).  A notification row WITHOUT a user_id
(a broadcast, e.g. "a machine went offline") must reach every registered device
that is not revoked and not blocked, each person asked once with their own
mute / style / Do Not Disturb settings via the optional ``delivery_check``.

The seven card tests plus one real-path test: a broadcast row stored through
NotificationStore.add() reaches the device sender, and of two people of whom
one may not see it, the phone of that one gets nothing.
"""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from tinyagentos.auth import AuthManager, AuthStoreCorruptError
from tinyagentos.device_push_audience import broadcast_check, is_for_everyone
from tinyagentos.device_store import DeviceStore
from tinyagentos.notifications import NotificationStore
from tinyagentos.notifications_push import send_device_push

_BROADCAST_ROW = {
    "id": 1,
    "title": "Machine offline",
    "message": "The machine gpu went offline",
    "source": "worker.leave",
    "user_id": None,
    "data": {},
}


class _RecordingApns:
    def __init__(self):
        self.sent = []

    async def send(self, push_token, payload, *, topic=None):
        self.sent.append(push_token)
        return True

    async def aclose(self):
        pass


class _RecordingUP:
    def __init__(self):
        self.sent = []

    async def send(self, push_token, payload):
        self.sent.append(push_token)
        return True

    async def aclose(self):
        pass


async def _broadcast_send(store, delivery_check=None, row=None):
    apns, up = _RecordingApns(), _RecordingUP()
    kwargs = {} if delivery_check is None else {"delivery_check": delivery_check}
    result = await send_device_push(
        row or _BROADCAST_ROW,
        device_store=store,
        apns_sender=apns,
        up_sender=up,
        **kwargs,
    )
    return result, sorted(apns.sent + up.sent)


@pytest_asyncio.fixture
async def device_store(tmp_path):
    store = DeviceStore(tmp_path / "devices.db")
    await store.init()
    try:
        yield store
    finally:
        await store.close()


@pytest.mark.asyncio
class TestBroadcastDevicePush:
    async def test_broadcast_reaches_two_peoples_phones(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        await device_store.register(user_id="bob", platform="android", push_token="bob-phone")

        async def allow_all(user_id):
            return True

        result, tokens = await _broadcast_send(device_store, allow_all)
        assert tokens == ["alice-phone", "bob-phone"]
        assert result["sent"] == 2

    async def test_broadcast_skips_a_person_whose_check_says_no(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        await device_store.register(user_id="bob", platform="android", push_token="bob-phone")

        async def not_bob(user_id):
            return user_id != "bob"

        result, tokens = await _broadcast_send(device_store, not_bob)
        assert tokens == ["alice-phone"]
        assert result["sent"] == 1

    async def test_broadcast_check_runs_once_per_person_with_two_phones(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone-1")
        await device_store.register(user_id="alice", platform="android", push_token="alice-phone-2")
        await device_store.register(user_id="bob", platform="ios", push_token="bob-phone")
        calls = []

        async def allow_all(user_id):
            calls.append(user_id)
            return True

        _, tokens = await _broadcast_send(device_store, allow_all)
        assert tokens == ["alice-phone-1", "alice-phone-2", "bob-phone"]
        assert sorted(calls) == ["alice", "bob"]

    async def test_broadcast_without_check_sends_nothing(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        result, tokens = await _broadcast_send(device_store)
        assert tokens == []
        assert result == {"sent": 0, "failed": 0, "skipped": 0, "removed": 0}

    async def test_broadcast_raising_check_does_not_stop_the_others(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        await device_store.register(user_id="bob", platform="android", push_token="bob-phone")

        async def alice_raises(user_id):
            if user_id == "alice":
                raise RuntimeError("prefs unavailable")
            return True

        result, tokens = await _broadcast_send(device_store, alice_raises)
        assert tokens == ["bob-phone"]
        assert result["sent"] == 1

    async def test_broadcast_skips_revoked_and_blocked_devices(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        gone = await device_store.register(user_id="carol", platform="ios", push_token="carol-revoked")
        blocked = await device_store.register(user_id="dave", platform="android", push_token="dave-blocked")
        # Unpairing deletes the row today; an older revoked row may still be
        # stored, so mark one revoked directly.
        await device_store._db.execute(
            "UPDATE devices SET revoked = 1 WHERE device_id = ?", (gone["device_id"],)
        )
        await device_store._db.commit()
        assert await device_store.block(blocked["device_id"])
        checked = []

        async def allow_all(user_id):
            checked.append(user_id)
            return True

        result, tokens = await _broadcast_send(device_store, allow_all)
        assert tokens == ["alice-phone"]
        assert result["sent"] == 1
        assert sorted(checked) == ["alice"]

    async def test_a_device_without_a_person_gets_nothing(self, device_store):
        # Default settings would say yes for a person who does not exist.
        await device_store.register(user_id="", platform="ios", push_token="nobody")
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        checked = []

        async def allow_all(user_id):
            checked.append(user_id)
            return True

        _, tokens = await _broadcast_send(device_store, allow_all)
        assert tokens == ["alice-phone"]
        assert checked == ["alice"]

    async def test_personal_row_is_unchanged_and_ignores_the_check(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        await device_store.register(user_id="bob", platform="android", push_token="bob-phone")
        calls = []

        async def deny_all(user_id):
            calls.append(user_id)
            return False

        row = dict(_BROADCAST_ROW, user_id="alice")
        result, tokens = await _broadcast_send(device_store, deny_all, row=row)
        assert tokens == ["alice-phone"]
        assert result["sent"] == 1
        assert calls == []

    @pytest.mark.parametrize("source", ["agent_registry", "decisions", "broker", "agent", "agents.deploy",
                                        "agent.paused", "disk_quota", "system.lifecycle", "", None])
    async def test_a_row_about_one_person_without_a_recipient_stays_off_phones(self, device_store, source):
        """A renamed agent or a permission question is one person's business: the
        row names nobody, so no phone gets it, and nobody's settings are asked."""
        await device_store.register(user_id="bob", platform="ios", push_token="bob-phone")
        asked = []

        async def allow_all(user_id):
            asked.append(user_id)
            return True

        result, tokens = await _broadcast_send(device_store, allow_all, row=dict(_BROADCAST_ROW, source=source))
        assert (tokens, asked, result["sent"]) == ([], [], 0)

    async def test_a_device_blocked_while_the_checks_run_gets_nothing(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        lost = await device_store.register(user_id="bob", platform="ios", push_token="bob-phone")

        async def bob_blocks_meanwhile(user_id):
            await device_store.block(lost["device_id"])
            return True

        _, tokens = await _broadcast_send(device_store, bob_blocks_meanwhile)
        assert tokens == ["alice-phone"]

    async def test_a_blocked_device_gets_no_personal_alert_either(self, device_store):
        await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
        lost = await device_store.register(user_id="alice", platform="ios", push_token="alice-lost")
        assert await device_store.block(lost["device_id"])
        _, tokens = await _broadcast_send(device_store, row=dict(_BROADCAST_ROW, user_id="alice"))
        assert tokens == ["alice-phone"]

    async def test_a_dead_token_of_a_blocked_device_keeps_the_block(self, device_store):
        """The stored push token is how a blocked phone is known when it asks again."""
        lost = await device_store.register(user_id="alice", platform="ios", push_token="alice-lost")
        assert await device_store.block(lost["device_id"])
        assert await device_store.clear_push_token(lost["device_id"], "alice-lost") is False
        assert await device_store.find_blocked_by_push_token("alice", "alice-lost") == lost["device_id"]


@pytest.mark.parametrize("source", ["worker.leave", "worker.online", "backend.down", "system.update", "system.maintenance"])
def test_machine_and_system_rows_are_for_everyone(source):
    assert is_for_everyone(source)


@pytest.mark.asyncio
async def test_a_person_whose_account_is_gone_gets_nothing(tmp_path):
    """Default settings say yes, also for somebody who was removed."""
    auth = AuthManager(tmp_path)
    auth.setup_user("alice", "Alice", "", "a-long-password-1")
    alice = auth.find_user("alice")["id"]
    notif = NotificationStore(tmp_path / "notif.db")
    await notif.init()
    try:
        check = broadcast_check(auth, notif, "worker.leave")
        assert await check(alice) is True
        assert await check("removed-person") is False
        assert await check("") is True  # an old install with one password has no person ids
        await notif.set_event_pref(alice, "worker.leave", muted=True)
        assert await check(alice) is False
    finally:
        await notif.close()


@pytest.mark.asyncio
async def test_an_unreadable_account_list_sends_nobody_a_browser_alert(tmp_path):
    """send_web_push keeps a person whose check raises, so the check itself must say no."""
    class _Unreadable:
        def get_user_by_id(self, user_id):
            raise AuthStoreCorruptError("unreadable")

    notif = NotificationStore(tmp_path / "notifications.db")
    await notif.init()
    try:
        check = broadcast_check(_Unreadable(), notif, "worker.leave")
        assert await check("alice") is False
        assert await check("") is True
    finally:
        await notif.close()


@pytest.mark.asyncio
class TestBroadcastThroughTheRealStorePath:
    async def test_store_broadcast_reaches_the_device_sender_and_honours_prefs(self, tmp_path):
        """The real path: a row with no user stored through NotificationStore.add()
        reaches the device sender; of two people, the one whose prefs say no gets
        nothing on their phone."""
        notif = NotificationStore(tmp_path / "notif.db")
        await notif.init()
        devices = DeviceStore(tmp_path / "devices.db")
        await devices.init()
        try:
            await devices.register(user_id="alice", platform="ios", push_token="alice-phone")
            await devices.register(user_id="bob", platform="android", push_token="bob-phone")
            # Bob mutes the source; Alice does not.
            await notif.set_event_pref("bob", "worker.leave", muted=True)

            apns, up = _RecordingApns(), _RecordingUP()
            source = _BROADCAST_ROW["source"]

            async def delivery_check(user_id):
                return await notif.live_delivery_allowed(user_id, source)

            async def push_sender(row):
                await send_device_push(
                    row,
                    device_store=devices,
                    apns_sender=apns,
                    up_sender=up,
                    delivery_check=delivery_check,
                )

            notif.set_push_sender(push_sender)
            await notif.add(
                _BROADCAST_ROW["title"],
                _BROADCAST_ROW["message"],
                source=source,
                user_id=None,
            )
            # The store dispatches the sender as a background task; await the
            # store's own task set (bounded) so the real path runs to done.
            tasks = list(notif._push_tasks)
            assert tasks, "add() must schedule a push task"
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)
            assert sorted(apns.sent + up.sent) == ["alice-phone"]
        finally:
            await devices.close()
            await notif.close()


@pytest.mark.asyncio
async def test_device_removed_between_two_sends(device_store):
    """Bug 1: if a device is removed from the store while a notice is being sent,
    it should be skipped (not receive the alert)."""
    await device_store.register(user_id="alice", platform="ios", push_token="alice-phone")
    async def allow_alice(user_id):
        return user_id == "alice"

    # First send: alice gets the notice
    result1, tokens1 = await _broadcast_send(device_store, allow_alice)
    assert "alice-phone" in tokens1

    # Simulate device removal: delete the device row from the store
    all_devs = await device_store.list_deliverable()
    dev = all_devs[0]
    await device_store._db.execute("DELETE FROM devices WHERE device_id = ?", (dev["device_id"],))
    await device_store._db.commit()

    # Second send after device removal: alice should be skipped
    result2, tokens2 = await _broadcast_send(device_store, allow_alice)
    # The removed device should be skipped; since alice is the only device,
    # she should not get the notice
    assert "alice-phone" not in tokens2


@pytest.mark.asyncio
async def test_address_changed_between_two_sends(device_store):
    """Bug 2: if a phone's push address changes while a notice is being sent,
    the new address should get the notice and the old one nothing."""
    await device_store.register(user_id="alice", platform="ios", push_token="alice-phone-old")
    async def allow_alice(user_id):
        return user_id == "alice"

    result, tokens = await _broadcast_send(device_store, allow_alice)
    assert "alice-phone-old" in tokens

    # Simulate address change: update the push token on the device to new value
    all_devs = await device_store.list_deliverable()
    dev = all_devs[0]
    await device_store.update_push_token(dev["device_id"], "alice-phone-new")
    # The fix: _send_one_device re-reads the device fresh, so it will
    # use the new address. Test that a second send reaches the new token.
    result2, tokens2 = await _broadcast_send(device_store, allow_alice)
    assert "alice-phone-new" in tokens2


@pytest.mark.asyncio
async def test_410_then_block_then_registration(device_store):
    """Bug 3: 410 clears push address, then block, then registration with
    same address: device treated as blocked."""
    lost = await device_store.register(user_id="alice", platform="ios", push_token="alice-lost")
    # Simulate 410: clear the push token
    await device_store.clear_push_token(lost["device_id"], "alice-lost")
    # Block the device
    assert await device_store.block(lost["device_id"])
    # Re-register with same push token
    new_device = await device_store.register(user_id="alice", platform="ios", push_token="alice-lost")
    # Send broadcast: device should be treated as blocked (skipped)
    async def allow_all(user_id):
        return True
    result, tokens = await _broadcast_send(device_store, allow_all)
    # The re-registered device should be skipped because it's treated as blocked
    assert "alice-lost" not in tokens


@pytest.mark.asyncio
async def test_410_without_block_then_registration(device_store):
    """Bug 3: 410 without a block, then registration with same address: works."""
    lost = await device_store.register(user_id="alice", platform="ios", push_token="alice-lost")
    # Simulate 410: clear the push token (device not blocked)
    await device_store.clear_push_token(lost["device_id"], "alice-lost")
    # Re-register with same push token (no block)
    new_device = await device_store.register(user_id="alice", platform="ios", push_token="alice-lost")
    # Send broadcast: device should receive the notice normally
    async def allow_all(user_id):
        return True
    result, tokens = await _broadcast_send(device_store, allow_all)
    assert "alice-lost" in tokens
