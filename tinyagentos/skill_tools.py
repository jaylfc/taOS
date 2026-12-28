"""Tool definitions for an agent's assigned skills.

One place builds the list, used by ``GET /api/skill-exec/tools`` and by the
taOS MCP server, so both always agree on what an agent may call.
"""
from __future__ import annotations


async def build_tool_defs(skill_store, agent_name: str, implemented) -> list[dict]:
    skills = await skill_store.get_agent_skills(agent_name)
    tools = []
    for skill in skills:
        schema = skill.get("tool_schema") or {}
        if not schema:
            continue
        skill_id = skill["id"]
        # Only advertise skills that have a wired implementation: orphaned
        # rows (seeded with INSERT OR IGNORE, then removed from the default
        # set) survive in the skills table but would 501 on call.
        if skill_id not in implemented:
            continue
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": schema.get("name", skill_id),
                    "description": schema.get("description", skill.get("description", "")),
                    "parameters": schema.get("input_schema", {}),
                },
                "skill_id": skill_id,
                "exec_url": f"/api/skill-exec/{skill_id}/call",
            }
        )
    return tools
