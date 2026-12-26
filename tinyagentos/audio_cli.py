from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
from typing import Any

NODE_ID_RE = re.compile(r"^[0-9]{1,6}$")

AUDIO_TIMEOUT_S = 4

_METADATA_NAME_RE = re.compile(r'name\s*[:=]\s*"?([^",}\s]+)"?')


def parse_get_volume(text: str) -> dict[str, Any] | None:
    """Parse `wpctl get-volume <id>` output, or None if it is not a reading.

    Recognised shapes:
      "Volume: 0.62"
      "Volume: 0.62 [MUTED]"
    """
    if not text:
        return None
    first_line = text.strip().splitlines()[0] if text.strip() else ""
    parts = first_line.split()
    volume = None
    for index, token in enumerate(parts):
        if token.rstrip(":").lower() == "volume" and index + 1 < len(parts):
            try:
                volume = float(parts[index + 1])
            except ValueError:
                volume = None
            break
    if volume is None:
        return None
    return {"volume": volume, "muted": "[MUTED]" in first_line.upper()}


def _metadata_node_name(value: Any) -> str | None:
    """The node name carried by a WirePlumber default-node metadata value.

    The value is either an object carrying a "name" key or, in the raw
    pw-dump shape, a string like `{ index : 44, name : alsa_output... }`.
    """
    if isinstance(value, dict):
        name = value.get("name")
        return name if isinstance(name, str) else None
    if isinstance(value, str):
        match = _METADATA_NAME_RE.search(value)
        return match.group(1) if match else None
    return None


def parse_pw_dump(json_text: str) -> dict[str, Any]:
    """Parse `pw-dump` JSON output into audio nodes and default names.

    Returns {"sinks": [...], "sources": [...], "default_sink": str | None,
    "default_source": str | None}. A node is an object with
    type == "PipeWire:Interface:Node" whose info.props["media.class"] is
    Audio/Sink or Audio/Source; each entry carries id, name (from
    node.name) and description (from node.description). Defaults come from
    the PipeWire:Interface:Metadata object whose props["metadata.name"] is
    "default", keys default.audio.sink / default.audio.source.

    Volume is deliberately NOT read here: pw-dump channelVolumes is a cubic
    scale that differs from wpctl, so volume stays on `wpctl get-volume <id>`.
    """
    try:
        data = json.loads(json_text)
    except Exception:
        data = []
    if not isinstance(data, list):
        data = []

    sinks: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    default_sink: str | None = None
    default_source: str | None = None

    for obj in data:
        if not isinstance(obj, dict):
            continue
        obj_type = obj.get("type")
        if obj_type == "PipeWire:Interface:Node":
            info = obj.get("info")
            props = info.get("props", {}) if isinstance(info, dict) else {}
            if not isinstance(props, dict):
                props = {}
            media_class = props.get("media.class")
            if media_class not in ("Audio/Sink", "Audio/Source"):
                continue
            node = {
                "id": obj.get("id"),
                "name": props.get("node.name", ""),
                "description": props.get("node.description", ""),
            }
            if media_class == "Audio/Sink":
                sinks.append(node)
            else:
                sources.append(node)
        elif obj_type == "PipeWire:Interface:Metadata":
            props = obj.get("props", {})
            if not isinstance(props, dict) or props.get("metadata.name") != "default":
                continue
            default_sink = _metadata_node_name(props.get("default.audio.sink"))
            default_source = _metadata_node_name(props.get("default.audio.source"))

    return {
        "sinks": sinks,
        "sources": sources,
        "default_sink": default_sink,
        "default_source": default_source,
    }


def _check_node(node: str) -> None:
    if not isinstance(node, str) or (
        not NODE_ID_RE.fullmatch(node) and node != "@DEFAULT_AUDIO_SINK@"
    ):
        raise ValueError("Invalid node: %r" % (node,))


def set_volume_argv(node: str, volume: float) -> list[str]:
    """argv for `wpctl set-volume <node> <volume>`, volume clamped 0.0..1.5."""
    _check_node(node)
    volume = max(0.0, min(1.5, float(volume)))
    return ["wpctl", "set-volume", node, "%.2f" % volume]


def set_mute_argv(node: str, muted: bool) -> list[str]:
    """argv for `wpctl set-muted <node> <true|false>`."""
    _check_node(node)
    return ["wpctl", "set-muted", node, "true" if muted else "false"]


def set_default_argv(node: str) -> list[str]:
    """argv for `wpctl set-default <node>`."""
    _check_node(node)
    return ["wpctl", "set-default", node]


def run_sync_with_process(argv: list[str], runtime_dir: str) -> tuple[int, str | None]:
    """Synchronous mirror of `run`: argv list, XDG_RUNTIME_DIR, 4 s timeout.

    Never raises: rc 127 when the binary is missing, 124 on timeout.
    """
    env = dict(os.environ, XDG_RUNTIME_DIR=runtime_dir)
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=AUDIO_TIMEOUT_S,
            env=env,
        )
    except FileNotFoundError:
        return 127, None
    except subprocess.TimeoutExpired:
        return 124, None
    except Exception:
        return 1, None
    return proc.returncode, proc.stdout if proc.stdout else None


async def _drain_after_kill(proc) -> None:
    """Drain process pipes after kill, shielding from cancellation."""
    task = asyncio.ensure_future(proc.communicate())
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
    try:
        task.result()
    except ProcessLookupError:
        pass
    if cancelled:
        raise asyncio.CancelledError()


async def run(argv: list[str], runtime_dir: str) -> tuple[int, str | None]:
    """Run argv with XDG_RUNTIME_DIR=runtime_dir and a 4 s timeout.

    Returns (rc, stdout); rc 127 when the binary is missing, 124 on timeout.
    Never raises, except to propagate cancellation.
    """
    env = dict(os.environ, XDG_RUNTIME_DIR=runtime_dir)
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=AUDIO_TIMEOUT_S)
        rc = proc.returncode if proc.returncode is not None else 1
        if rc != 0:
            return rc, None
        text = (out or b"").decode(errors="replace")
        return rc, text if text else None
    except FileNotFoundError:
        return 127, None
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        try:
            await _drain_after_kill(proc)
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
                await _drain_after_kill(proc)
            except ProcessLookupError:
                pass
        raise
    except Exception:
        return 1, None