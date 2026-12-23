"""The owner's page "Runs on": see, correct and remove the link between an
agent and the machine it runs on."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.coding_live.agent_sessions import link_agent
from tinyagentos.device_agents import owned_registry_agents
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.routes.coding_collectors import signed_in_person

router = APIRouter()

_LINKS = "/api/coding-sessions/collector/agent-links"


class LinkIn(BaseModel):
    """Neither of the two: this agent has no machine."""
    model_config = ConfigDict(extra="forbid", strict=True)

    container_id: str = ""
    machine: str = ""
    project: str = ""


def _link_of(rows: list[dict]) -> dict:
    """Of an agent that joined more than once: the link that counts, under
    whichever id it was set."""
    none = {"container_id": "", "machine": "", "project": "", "set_by": ""}
    return next((r for r in rows if r["container_id"] or r["machine"]), rows[0] if rows else none)


@router.get(_LINKS)
async def agent_links(request: Request, user_id: str = Depends(signed_in_person)):
    state = request.app.state
    links = await state.coding_live_store.agent_links(user_id)
    agents = [{"id": a["canonical_id"], "name": a["name"],
               **_link_of([links[c] for c in a["ids"] if c in links])}
              for a in await owned_registry_agents(state, user_id)]
    projects = await state.coding_live_store.projects_to_choose(user_id)
    places = [{"name": c["machine"], "container_id": c["container_id"],
               "machine": "" if c["container_id"] else c["machine"],
               "projects": projects.get(c["collector_id"], [])}
              for c in await state.coding_live_store.list_collectors(user_id)]
    return {"agents": sorted(agents, key=lambda a: a["name"].lower()), "places": places}


@router.put(_LINKS + "/{canonical_id}")
async def set_agent_link(
    canonical_id: str, body: LinkIn, request: Request, user_id: str = Depends(signed_in_person)
):
    state = request.app.state
    # The same agent joined more than once is one line here: its other ids keep no link of their own.
    others = [i for agent in await owned_registry_agents(state, user_id)
              if canonical_id in agent["ids"] for i in agent["ids"]]
    refused = await link_agent(state, canonical_id, container_id=body.container_id, machine=body.machine,
                               project=body.project, by_user=user_id, instead_of=others)
    if refused:
        return JSONResponse({"error": refused}, status_code=404)
    await announce(request.app.state, user_id, CHANGED, "")
    return {"linked": bool(body.container_id or body.machine)}
