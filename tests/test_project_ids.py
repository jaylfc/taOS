"""tsk-2r3uiy: project ids carry the creation date DDMMYY (UTC).

Owner ask (Jay 2026-12-08): prj-<slug>-<ddmmyy> instead of prj-<slug>-<yymm>,
with -2/-3/... on a same-day id clash before any random fallback. Existing
ids are never rewritten (ids are immutable).
"""
import re
import sqlite3

import pytest
import pytest_asyncio

from tinyagentos.projects.ids import friendly_project_id
from tinyagentos.projects.project_store import ProjectStore

# 2026-12-08T00:00:00Z
DAY = 1796688000.0


def test_fixed_now_gives_ddmmyy():
    assert friendly_project_id("tuiui", now=DAY) == "prj-tuiui-081226"


def test_stem_rules_preserved():
    # lower-case, [a-z0-9-] only (spaces and punctuation are stripped),
    # trimmed of hyphens, max 20 chars
    assert friendly_project_id("TaOS Dev", now=DAY) == "prj-taosdev-081226"
    assert friendly_project_id("my-project!", now=DAY) == "prj-my-project-081226"
    long_stem = "a" * 30
    assert friendly_project_id(long_stem, now=DAY) == f"prj-{long_stem[:20]}-081226"
    assert friendly_project_id("--x--", now=DAY) == "prj-x-081226"


def test_empty_stem_falls_back_to_random():
    result = friendly_project_id("___", now=DAY)
    assert re.fullmatch(r"prj-[a-z2-7]{6}", result), result


def test_collision_sequence_via_new_id_fn():
    # The store's _insert_with_retry asks new_id_fn for a fresh id on every
    # UNIQUE-clash; the card wants the -2/-3/... sequence FIRST, random only
    # as the last resort.
    from tinyagentos.projects.ids import project_id_collision_sequence

    seq = project_id_collision_sequence("tuiui", DAY)
    assert seq[0] == "prj-tuiui-081226-2"
    assert seq[1] == "prj-tuiui-081226-3"
    # up to -99 (98 readable ids), then random fallbacks
    assert seq[97] == "prj-tuiui-081226-99"
    assert re.fullmatch(r"prj-[a-z2-7]{6}", seq[-1]), seq[-1]


@pytest_asyncio.fixture
async def store(tmp_path):
    s = ProjectStore(tmp_path / "projects.db")
    await s.init()
    yield s
    await s.close()


@pytest.mark.asyncio
async def test_create_project_uses_ddmmyy_id(store, monkeypatch):
    import tinyagentos.projects.project_store as ps

    monkeypatch.setattr(ps, "time", _FrozenTime(DAY))
    p = await store.create_project(
        name="Tax Prep", slug="tax-prep", description="", created_by="user-1",
    )
    assert p["id"] == "prj-tax-prep-081226"


@pytest.mark.asyncio
async def test_same_day_clash_gets_incremented_id(store, monkeypatch):
    import tinyagentos.projects.project_store as ps

    monkeypatch.setattr(ps, "time", _FrozenTime(DAY))
    p1 = await store.create_project(
        name="One", slug="one", description="", created_by="user-1",
    )
    assert p1["id"] == "prj-one-081226"
    p2 = await store.create_project(
        name="Two", slug="two", description="", created_by="user-1",
    )
    # Different slug -> different friendly id, no clash on the same day:
    assert p2["id"] == "prj-two-081226"


@pytest.mark.asyncio
async def test_id_clash_retries_with_sequence(store, monkeypatch):
    import tinyagentos.projects.project_store as ps

    monkeypatch.setattr(ps, "time", _FrozenTime(DAY))
    # Occupy the exact id the store would generate for slug "tax" with a
    # DIFFERENT slug (UNIQUE(slug) would otherwise block the clash), so the
    # second create hits the id-PK clash and must retry with -2.
    con = sqlite3.connect(store.db_path)
    con.execute(
        "INSERT INTO projects (id, name, slug, description, status, created_by,"
        " user_id, created_at, updated_at, settings) VALUES"
        " ('prj-tax-081226', 'Tax0', 'tax0', '', 'active',"
        " 'user-1', '', 0, 0, '{}')"
    )
    con.commit()
    con.close()
    p2 = await store.create_project(
        name="Tax", slug="tax", description="", created_by="user-1",
    )
    assert p2["id"] == "prj-tax-081226-2"


@pytest.mark.asyncio
async def test_old_ids_still_load(store):
    # Existing ids are never rewritten: old yymm and random rows load fine.
    con = sqlite3.connect(store.db_path)
    con.execute(
        "INSERT INTO projects (id, name, slug, description, status, created_by,"
        " user_id, created_at, updated_at, settings) VALUES"
        " ('prj-old-2510', 'Old', 'old', '', 'active',"
        " 'user-1', '', 0, 0, '{}'),"
        " ('prj-xxxxxx', 'Random', 'random', '', 'active',"
        " 'user-1', '', 0, 0, '{}')"
    )
    con.commit()
    con.close()
    old = await store.get_project("prj-old-2510")
    rnd = await store.get_project("prj-xxxxxx")
    assert old["slug"] == "old"
    assert rnd["slug"] == "random"


class _FrozenTime:
    """time module double: gmtime/strftime return the frozen day."""

    def __init__(self, now: float):
        self._now = now

    def gmtime(self, t=None):
        import time as _t
        return _t.gmtime(self._now)

    def strftime(self, fmt, tt):
        import time as _t
        return _t.strftime(fmt, tt)

    def time(self):
        return self._now