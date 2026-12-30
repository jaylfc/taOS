"""The plan and preview tell when a version was made (UTC, from git)."""
from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.asyncio

ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


async def test_preview_and_plan_carry_commit_dates(farm_factory, repo):
    async with farm_factory() as farm:
        await farm.worker("one")
        got = (await farm.client.get("/api/updates/plan")).json()
        preview = got["preview"]
        assert ISO_Z.match(preview["target"]["date"])
        by_kind = {d["kind"]: d for d in preview["devices"]}
        # controller runs the checkout HEAD (repo.running)
        assert ISO_Z.match(by_kind["controller"]["running_date"])
        # worker reported a running commit => date is known
        if by_kind["worker"]["running"]:
            assert ISO_Z.match(by_kind["worker"]["running_date"])
        else:
            assert by_kind["worker"]["running_date"] is None

        await farm.press()
        plan = (await farm.client.get("/api/updates/plan")).json()["plan"]
        assert ISO_Z.match(plan["target"]["date"])
        for dev in plan["devices"]:
            if dev["running"]:
                assert ISO_Z.match(dev["running_date"])
            else:
                assert dev["running_date"] is None


async def test_a_date_unknown_now_is_found_after_the_commit_arrived(monkeypatch, tmp_path):
    from tinyagentos import build_info

    answers = [None, {"commit": "a" * 9, "date": "2026-12-30T10:00:00Z", "changes": None}]

    async def look(_folder, _ref, since=None):
        return answers.pop(0)

    monkeypatch.setattr(build_info, "build_info", look)
    commit = "a" * 40
    assert await build_info.build_date(tmp_path, commit) is None
    assert await build_info.build_date(tmp_path, commit) == "2026-12-30T10:00:00Z"
    assert await build_info.build_date(tmp_path, commit) == "2026-12-30T10:00:00Z"   # remembered, not asked again
