"""Two saves of the desktop settings at once, and where the lock screen's
picture is worked out.
"""
from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos import lock_picture
from tinyagentos.desktop_settings import DesktopSettingsStore


@pytest_asyncio.fixture()
async def store(tmp_path):
    made = DesktopSettingsStore(tmp_path / "desktop.db")
    await made.init()
    yield made
    await made.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("saved_before", [False, True])
async def test_two_overlapping_saves_keep_both_fields(store, saved_before):
    if saved_before:
        await store.update_settings("user", {"mode": "light"})
    await asyncio.gather(
        store.update_settings("user", {"wallpaper": "dune-taos"}),
        store.update_settings("user", {"wallpaperScheme": "light"}),
    )
    got = await store.get_settings("user")
    assert (got["wallpaper"], got["wallpaperScheme"]) == ("dune-taos", "light")


@pytest.mark.asyncio
async def test_a_save_replaces_whole_values_and_can_save_nothing(store):
    await store.update_settings("user", {"extra": {"a": 1, "b": 2}, 'odd."key': True})
    await store.update_settings("user", {"extra": {"c": 3}, "accentColor": None})
    got = await store.get_settings("user")
    assert got["extra"] == {"c": 3}
    assert got["accentColor"] is None
    assert got['odd."key'] is True
    assert got["lockOwn"] is False and got["dockMagnification"] is False


@pytest.mark.asyncio
async def test_the_picture_folders_are_read_off_the_event_loop(store, monkeypatch):
    seen = []

    def style_for(settings):
        seen.append(threading.current_thread())
        return ""

    monkeypatch.setattr(lock_picture, "style_for", style_for)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(desktop_settings=store)))
    await lock_picture.dress(request, "<head></head>")
    assert seen and seen[0] is not threading.current_thread()
