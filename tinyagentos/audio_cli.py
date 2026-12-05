from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

WPCTL_TIMEOUT_S = 4

NODE_ID_RE = re.compile(r"^[0-9]{1,6}$")


def parse_get_volume(text: str) -> dict[str, float | bool] | None:
    """Parse `wpctl get-volume` output.

    Expected formats:
      Volume: 0.62
      Volume: 0.62 [MUTED]
    """
    if not text:
        return None
    match = re.search(r"Volume:\s+([0-9.]+)(?:\s+\[MUTED\])?", text.strip())
    if not match:
        return None
    try:
        volume = float(match.group(1))
    except ValueError:
        return None
    muted = "[MUTED]" in text
    return {"volume": volume, "muted": muted}


def parse_pw_dump(json_text: str) -> dict[str, Any]:
    """Parse `pw-dump` JSON output.

    Returns dict with keys: sinks, sources, default_sink, default_source.
    """
    result: dict[str, Any] = {
        "sinks": [],
        "sources": [],
        "default_sink": None,
        "default_source": None,
    }

    if not json_text or not json_text.strip():
        return result

    try:
        data = json.loads(json_text)
    except json.JSONDecodeError:
        return result

    if not isinstance(data, list):
        return result

    node_name_to_id: dict[str, str] = {}

    for obj in data:
        if not isinstance(obj, dict):
            continue
        obj_type = obj.get("type")
        if obj_type == "PipeWire:Interface:Node":
            info = obj.get("info") or {}
            props = info.get("props") or {}
            media_class = props.get("media.class")
            node_id = str(obj.get("id", ""))
            node_name = obj.get("name") or ""
            node_desc = obj.get("description") or ""

            if media_class == "Audio/Sink":
                result["sinks"].append({
                    "id": node_id,
                    "name": node_name,
                    "description": node_desc,
                })
                if node_name:
                    node_name_to_id[node_name] = node_id
            elif media_class == "Audio/Source":
                result["sources"].append({
                    "id": node_id,
                    "name": node_name,
                    "description": node_desc,
                })
                if node_name:
                    node_name_to_id[node_name] = node_id
        elif obj_type == "PipeWire:Interface:Metadata":
            props = obj.get("props") or {}
            if props.get("metadata.name") == "default":
                sink_val = props.get("default.audio.sink")
                source_val = props.get("default.audio.source")
                if isinstance(sink_val, dict) and "name" in sink_val:
                    sink_name = sink_val["name"]
                    result["default_sink"] = node_name_to_id.get(sink_name, sink_name)
                if isinstance(source_val, dict) and "name" in source_val:
                    source_name = source_val["name"]
                    result["default_source"] = node_name_to_id.get(source_name, source_name)

    return result


def _validate_node(node: str) -> None:
    if node == "@DEFAULT_AUDIO_SINK@":
        return
    if not NODE_ID_RE.match(node):
        raise ValueError(f"Invalid node: {node}")


def set_volume_argv(node: str, volume: float) -> list[str]:
    """Build argv for `wpctl set-volume`."""
    _validate_node(node)
    clamped = max(0.0, min(1.5, volume))
    formatted = f"{clamped:.2f}"
    return ["wpctl", "set-volume", node, formatted]


def set_mute_argv(node: str, muted: bool) -> list[str]:
    """Build argv for `wpctl set-muted`."""
    _validate_node(node)
    return ["wpctl", "set-muted", node, "true" if muted else "false"]


def set_default_argv(node: str) -> list[str]:
    """Build argv for `wpctl set-default`."""
    _validate_node(node)
    return ["wpctl", "set-default", node]


async def run(argv: list[str], runtime_dir: str) -> tuple[int, str | None]:
    """Execute argv with XDG_RUNTIME_DIR=runtime_dir, 4s timeout, never raises.

    Returns (returncode, stdout or None).
    """
    env = {**os.environ, "XDG_RUNTIME_DIR": runtime_dir}
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=WPCTL_TIMEOUT_S)
        rc = proc.returncode if proc.returncode is not None else 1
        if rc != 0:
            return rc, None
        stdout = (out or b"").decode(errors="replace").strip()
        return rc, stdout if stdout else None
    except FileNotFoundError:
        return 127, None
    except asyncio.TimeoutError:
        if proc is not None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await proc.communicate()
            except ProcessLookupError:
                pass
        return 124, None
    except asyncio.CancelledError:
        if proc is not None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await proc.communicate()
            except ProcessLookupError:
                pass
        raise
    except Exception:
        return 1, None


