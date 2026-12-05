"""Agent tool for listing installed apps and running windows with location.

Lets the agent see what apps are installed and what windows are currently
running, including their location (host, app-group, container, VM, device, web).
Read-only; the user manages apps and windows through the desktop.
"""
from __future__ import annotations

from fastapi import Request


LIST_APPS_WINDOWS_TOOL = {
    "name": "list_apps_windows",
    "description": (
        "List installed apps and running windows with their locations. "
        "Each app has a location (host, app-group:<name>, container:<id>, vm:<name>, "
        "device:<id>, web:<origin>). Each running window includes its app_id, location, "
        "title, and window_id. Use this to understand what the user has open and where "
        "apps are running from."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "include_windows": {"type": "boolean", "description": "Include running windows (default: true)."},
            "include_apps": {"type": "boolean", "description": "Include installed apps (default: true)."},
        },
    },
}


async def execute_list_apps_windows(args: dict, request: Request) -> dict:
    args = args or {}
    include_windows = args.get("include_windows", True)
    include_apps = args.get("include_apps", True)

    # Get the process store (running windows)
    process_store = getattr(request.app.state, "process_store", None)
    # Get the app registry (installed apps)
    registry = getattr(request.app.state, "registry", None)

    result = {"ok": True, "apps": [], "windows": []}

    if include_apps and registry is not None:
        try:
            apps = registry.list_available()
        except TypeError:
            apps = registry.list_available()

        for a in apps:
            app_id = getattr(a, "id", None)
            location = getattr(a, "location", "host")
            result["apps"].append({
                "id": app_id,
                "name": getattr(a, "name", "") or "",
                "category": getattr(a, "category", None),
                "location": location,
                "location_label": _location_label(location),
            })

    if include_windows and process_store is not None:
        try:
            windows = process_store.windows
            for w in windows:
                result["windows"].append({
                    "window_id": w.id,
                    "app_id": w.appId,
                    "location": w.location or "host",
                    "location_label": _location_label(w.location or "host"),
                    "title": w.title or "",
                    "focused": w.focused,
                    "minimized": w.minimized,
                    "maximized": w.maximized,
                })
        except Exception:
            pass

    result["count"] = len(result["apps"]) + len(result["windows"])
    return result


def _location_label(location: str) -> str:
    if not location or location == "host":
        return "This computer"
    if location.startswith("app-group:"):
        return f"App Group: {location[10:]}"
    if location.startswith("container:"):
        return f"Container: {location[10:]}"
    if location.startswith("vm:"):
        return f"VM: {location[3:]}"
    if location.startswith("device:"):
        return f"Device: {location[7:]}"
    if location.startswith("web:"):
        return f"Web: {location[4:]}"
    return location
