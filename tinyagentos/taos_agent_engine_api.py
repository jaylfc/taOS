"""What the chat and the two engine routes say about the taOS Agent's own engine."""
from __future__ import annotations

import os

from tinyagentos import opencode_engine, opencode_runtime, taos_agent_runtime
from tinyagentos.opencode_engine import engine_state
from tinyagentos.taos_agent_runtime import FRAMEWORK_OPENCODE, system_agent_framework


_SENTENCES = {
    "network": "The agent could not be set up because the download did not work. "
               "Check the internet connection, then press Repair.",
    "room": "There is not enough free space to set up the agent. Free at least 600 MB, then press Repair.",
    "damaged": "The agent's download was damaged. Press Repair to fetch it again.",
    "access": "taOS is not allowed to write into its own data folder, so the agent could not be set up. "
              "Repair the folder's rights, then press Repair.",
    "broken": "The agent's program was fetched but does not start on this computer. The log of taOS says why.",
    "busy": "This computer was too busy to start the agent's program. taOS tries again by itself, or press Repair.",
    "unsupported": "taOS cannot set up the agent on this kind of computer.",
}


def engine_message(st: dict) -> str:
    if st["state"] == "downloading":
        return "The agent is getting ready. This happens once and takes a minute or two."
    if st["state"] == "ready":
        return "The agent is ready."
    if st["state"] == "idle":
        return ""
    return _SENTENCES.get(st["reason"], "The agent could not be set up. Press Repair to try again.")


def start_engine_if_used(app_state) -> None:
    """At the controller's start. A controller whose agent runs on something else fetches nothing."""
    if system_agent_framework(app_state) == FRAMEWORK_OPENCODE:
        opencode_engine.start_engine_background(app_state)


async def choose_agent_and_start_its_engine(app_state) -> None:
    """At the controller's start, once the Secrets store is readable: which harness, then the program it needs."""
    await taos_agent_runtime.redecide_after_secrets_open(app_state)
    start_engine_if_used(app_state)


def _program_here(app_state) -> bool:
    """Whether a chat would find a program to start now."""
    found = opencode_runtime.resolve_opencode_binary(getattr(app_state, "data_dir", None))
    return bool(found) and os.access(found, os.X_OK)


def engine_state_payload(app_state) -> dict:
    """What the chat shows above itself. Asks a program for its version once: call it in a thread."""
    st = engine_state()
    if system_agent_framework(app_state) != FRAMEWORK_OPENCODE:
        st = {"state": "idle", "reason": None, "percent": None}
    elif st["state"] != "ready" and _program_here(app_state):
        # the agent answers with a program that was here already, whatever became of taOS's own download
        st = {"state": "ready", "reason": None, "percent": None}
    return {"engine": st, "message": engine_message(st)}


def engine_missing_response(app_state) -> dict:
    """The chat found no engine: start the setup and say so at once, the download is not waited for."""
    if engine_state()["state"] != "failed":
        opencode_engine.start_engine_background(app_state)
    st = engine_state()
    return {"error": engine_message(st), "code": "engine_missing", "engine": st}


def trigger_engine_repair(app_state) -> dict:
    running = engine_state()["state"] == "downloading"
    opencode_engine.start_engine_background(app_state, now=True)
    st = engine_state()
    return {"started": not running and st["state"] == "downloading", "engine": st, "message": engine_message(st)}
