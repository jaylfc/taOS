"""What the chat and the two engine routes say about the taOS Agent's own engine."""
from __future__ import annotations

from tinyagentos import opencode_engine
from tinyagentos.opencode_engine import engine_state
from tinyagentos.taos_agent_runtime import FRAMEWORK_OPENCODE, system_agent_framework


_SENTENCES = {
    "network": "The agent could not be set up because the download did not work. "
               "Check the internet connection, then press Repair.",
    "room": "There is not enough free space to set up the agent. Free at least 600 MB, then press Repair.",
    "damaged": "The agent's download was damaged. Press Repair to fetch it again.",
    "unsupported": "The agent cannot run on this processor.",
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


def engine_state_payload(app_state) -> dict:
    st = engine_state()
    if system_agent_framework(app_state) != FRAMEWORK_OPENCODE:
        st = {"state": "idle", "reason": None, "percent": None}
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
