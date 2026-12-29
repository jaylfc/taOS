"""tsk-2g3oow: extraction proofs + the four list tools (lead msg 17412).

RED for the narrow-extraction path and the four MCP tools
(list_show, list_add, list_change, list_order).

The three extraction proofs the lead asked for:
1. The seeded rows of the three OLD tools (todo_list_lists, todo_add_item,
   todo_set_done) are the same before and after the move (id, schema,
   frameworks, target).
2. An EXISTING database gets the four NEW rows at the next start.
3. _remove_orphan_skills keeps the four (they need their entries in
   SKILL_IMPLEMENTATIONS).

The first import (tinyagentos.skills_lists) does not exist yet on the base,
so collection errors RED for the whole module -- the legitimate new-module
RED. The store tests are async and driven through the real aiosqlite init().
"""

from __future__ import annotations

import json
import time

import pytest
import pytest_asyncio

from tinyagentos.skills import SkillStore
from tinyagentos.skills_lists import LIST_TOOL_DEFAULTS

# The three OLD todo tools, captured from skills.py BEFORE the move. The move
# must leave their seeded rows byte-identical (proof 1).
OLD_TOOL_IDS = ("todo_list_lists", "todo_add_item", "todo_set_done")

NEW_TOOL_IDS = ("list_show", "list_add", "list_change", "list_order")

ALL_SEVEN = OLD_TOOL_IDS + NEW_TOOL_IDS

# The exact pre-move definitions of the three OLD tools (id, name, category,
# description, tool_schema, frameworks, install_method, install_target).
EXPECTED_OLD_TOOLS: dict[str, dict] = {
    "todo_list_lists": {
        "id": "todo_list_lists",
        "name": "List Todo Lists",
        "category": "todo",
        "description": "List the non-archived todo lists the agent has access to",
        "tool_schema": {
            "name": "todo_list_lists",
            "description": "List the non-archived todo lists this agent has access to. Returns id, title, and updated_at for each list.",
            "input_schema": {"type": "object", "properties": {}},
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.todo_tools",
    },
    "todo_add_item": {
        "id": "todo_add_item",
        "name": "Add Todo Item",
        "category": "todo",
        "description": "Append a new item to a todo list the agent has access to",
        "tool_schema": {
            "name": "todo_add_item",
            "description": "Append a new item to a todo list this agent has access to. Use todo_list_lists first to get the list_id.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "list_id": {"type": "string", "description": "Id of the todo list (from todo_list_lists)."},
                    "text": {"type": "string", "description": "The item text to append."},
                },
                "required": ["list_id", "text"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.todo_tools",
    },
    "todo_set_done": {
        "id": "todo_set_done",
        "name": "Set Todo Item Done",
        "category": "todo",
        "description": "Mark a todo item done or not done on a list the agent has access to",
        "tool_schema": {
            "name": "todo_set_done",
            "description": "Mark a todo item done or not done. Use todo_list_lists to find the list_id and read the item ids. The agent needs access to the list (owner match).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "list_id": {"type": "string", "description": "Id of the todo list (from todo_list_lists)."},
                    "item_id": {"type": "string", "description": "Id of the todo item to mark."},
                    "done": {"type": "boolean", "description": "True to mark done, false to reopen."},
                },
                "required": ["list_id", "item_id", "done"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.todo_tools",
    },
}


@pytest_asyncio.fixture
async def store(tmp_path):
    s = SkillStore(tmp_path / "skills.db")
    await s.init()
    yield s
    await s.close()


async def _seed_rows(store: SkillStore) -> dict[str, dict]:
    """Read every builtin row back as {id: {id, name, category, description,
    tool_schema, frameworks, install_method, install_target}}."""
    cursor = await store._db.execute(
        "SELECT id, name, category, description, tool_schema, frameworks, "
        "install_method, install_target FROM skills WHERE install_method = 'builtin'"
    )
    rows = await cursor.fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        out[r[0]] = {
            "id": r[0], "name": r[1], "category": r[2], "description": r[3],
            "tool_schema": json.loads(r[4] or "{}"), "frameworks": json.loads(r[5] or "{}"),
            "install_method": r[6], "install_target": r[7],
        }
    return out


# ---------------------------------------------------------------------------
# The module shape the lead named.
# ---------------------------------------------------------------------------

def test_list_tool_defaults_has_all_seven():
    """LIST_TOOL_DEFAULTS carries the three OLD todo tools AND the four new
    list tools, in that order (todo_ were the last ones already)."""
    ids = [t["id"] for t in LIST_TOOL_DEFAULTS]
    assert ids == list(ALL_SEVEN), f"expected {list(ALL_SEVEN)}, got {ids}"


# ---------------------------------------------------------------------------
# Proof 1: the three OLD tools are the same before and after the move.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_proof1_old_tools_seeded_identical(store):
    """The three OLD todo tools seed to exactly their pre-move definitions
    after the move into skills_lists.py (id, schema, frameworks, target)."""
    rows = await _seed_rows(store)
    for tool_id, expected in EXPECTED_OLD_TOOLS.items():
        assert tool_id in rows, f"{tool_id} not seeded"
        actual = rows[tool_id]
        for field in ("id", "name", "category", "description", "tool_schema",
                      "frameworks", "install_method", "install_target"):
            assert actual[field] == expected[field], (
                f"{tool_id}.{field} changed after the move:\n"
                f"  expected {expected[field]!r}\n  actual   {actual[field]!r}"
            )


# ---------------------------------------------------------------------------
# Proof 2: an EXISTING database gets the four NEW rows at the next start.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_proof2_existing_db_gains_new_tools(tmp_path):
    """A database seeded by the OLD code (three todo tools only) gains the
    four new rows the next time the store starts and seeds again."""
    db_path = tmp_path / "skills.db"

    # First start: seed ONLY the three OLD tools, as the old code did.
    first = SkillStore(db_path)
    await first.init()
    for tool_id, expected in EXPECTED_OLD_TOOLS.items():
        await first._db.execute(
            "INSERT OR IGNORE INTO skills (id, name, category, description, "
            "tool_schema, frameworks, requires_services, install_method, "
            "install_target, installed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (
                expected["id"], expected["name"], expected["category"],
                expected["description"], json.dumps(expected["tool_schema"]),
                json.dumps(expected["frameworks"]), json.dumps([]),
                expected["install_method"], expected["install_target"], time.time(),
            ),
        )
    # init() already seeded the new rows; an old database has none of them.
    await first._db.execute(
        f"DELETE FROM skills WHERE id IN ({','.join('?' * len(NEW_TOOL_IDS))})",
        tuple(NEW_TOOL_IDS),
    )
    await first._db.commit()
    assert not set(NEW_TOOL_IDS) & set(await _seed_rows(first))
    await first.close()

    # Second start: the SAME database, now with the new code (LIST_TOOL_DEFAULTS
    # carries all seven). _seed_defaults runs again on init().
    second = SkillStore(db_path)
    await second.init()
    rows = await _seed_rows(second)
    await second.close()

    for tool_id in NEW_TOOL_IDS:
        assert tool_id in rows, f"existing db did not gain {tool_id} at next start"
    # The three OLD tools are still there (nothing was dropped).
    for tool_id in OLD_TOOL_IDS:
        assert tool_id in rows, f"existing db lost {tool_id}"


# ---------------------------------------------------------------------------
# Proof 3: _remove_orphan_skills keeps the four (they need SKILL_IMPLEMENTATIONS).
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_proof3_orphan_removal_keeps_new_tools(store):
    """The four new tools are not orphans: they have SKILL_IMPLEMENTATIONS
    entries, so _remove_orphan_skills leaves them alone."""
    from tinyagentos.routes.skill_exec import SKILL_IMPLEMENTATIONS

    # They must be implemented, or build_tool_defs would never advertise them.
    for tool_id in NEW_TOOL_IDS:
        assert tool_id in SKILL_IMPLEMENTATIONS, f"{tool_id} has no implementation"

    await store._remove_orphan_skills()
    rows = await _seed_rows(store)
    for tool_id in NEW_TOOL_IDS:
        assert tool_id in rows, f"_remove_orphan_skills deleted {tool_id}"


# ---------------------------------------------------------------------------
# The four NEW tools: signed-in identity only, no agent argument.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_new_tools_take_no_agent_argument(store):
    """None of the four tools names an agent in its schema: the agent is the
    one who is signed in (care item 1)."""
    rows = await _seed_rows(store)
    for tool_id in NEW_TOOL_IDS:
        assert tool_id in rows, f"{tool_id} not seeded"
        props = rows[tool_id]["tool_schema"].get("input_schema", {}).get("properties", {})
        for forbidden in ("agent_id", "agent_name", "agent", "owner", "user_id"):
            assert forbidden not in props, f"{tool_id} must not take {forbidden!r}"


@pytest.mark.asyncio
async def test_new_tools_have_expected_arguments(store):
    """list_show filters by state; list_add takes text+asked+question_id;
    list_change takes the change fields incl. base_version and question_id;
    list_order takes items."""
    rows = await _seed_rows(store)

    show_props = rows["list_show"]["tool_schema"]["input_schema"].get("properties", {})
    assert "state" in show_props, "list_show must filter by state"

    add_props = rows["list_add"]["tool_schema"]["input_schema"].get("properties", {})
    assert "text" in add_props and "asked" in add_props
    assert "question_id" in add_props, "list_add must link a question"

    change_props = rows["list_change"]["tool_schema"]["input_schema"].get("properties", {})
    for field in ("item_id", "state", "proof", "reason", "text", "base_version",
                  "question_id"):
        assert field in change_props, f"list_change missing {field}"

    order_props = rows["list_order"]["tool_schema"]["input_schema"].get("properties", {})
    assert "items" in order_props


@pytest.mark.asyncio
async def test_seeded_builtin_rows_match_implementations(store):
    """The repo-wide invariant still holds after the move: every builtin row
    has an implementation and vice versa (the four new tools are implemented)."""
    from tinyagentos.routes.skill_exec import SKILL_IMPLEMENTATIONS

    cursor = await store._db.execute(
        "SELECT id FROM skills WHERE install_method = 'builtin'"
    )
    rows = await cursor.fetchall()
    builtin_ids = {row[0] for row in rows}
    assert builtin_ids == set(SKILL_IMPLEMENTATIONS.keys())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
