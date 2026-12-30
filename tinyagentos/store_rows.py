"""Rows the Store shows: the choices of a model, and installed apps that left the catalogue."""
from __future__ import annotations


def shown_name(manifest, installed: dict) -> str:
    """The catalogue's name, else the one stored at install, else the id with a capital."""
    name = getattr(manifest, "name", None)
    if isinstance(name, str) and name:
        return name
    app_id = installed.get("id") or ""
    return installed.get("name") or app_id[:1].upper() + app_id[1:]


def slim_variants(manifest) -> list[dict]:
    """Id, name, size and backends of each variant of a model.

    The Store offers them as a choice instead of the resolver's own pick;
    ``backend`` is what its backend filter goes by.
    """
    if manifest.type != "model":
        return []
    out: list[dict] = []
    for variant in manifest.variants or []:
        if not isinstance(variant, dict) or not variant.get("id"):
            continue
        backends = (variant.get("requires", {}) or {}).get("backends", []) or []
        out.append({
            "id": variant["id"],
            "name": variant.get("name") or variant["id"],
            "size_mb": variant.get("size_mb") or 0,
            "backend": [b["id"] if isinstance(b, dict) else b for b in backends
                        if isinstance(b, str) or (isinstance(b, dict) and b.get("id"))],
        })
    return out


def retired_rows(request, type_filter: str | None = None) -> list[dict]:
    """Installed Docker apps the catalogue no longer has, so that they can still be opened and removed."""
    from tinyagentos.installers.packaged import uninstall_method

    if type_filter not in (None, "service"):
        return []
    registry = request.app.state.registry
    return [
        {
            "id": row["id"], "name": row["name"], "type": "service", "category": "",
            "version": row.get("version") or "", "icon": "",
            "description": "No longer in the Store. It keeps working until you remove it.",
            "requires": {}, "hardware_tiers": {}, "variants": [], "install_method": "docker",
            "installed": True, "state": "installed", "retired": True, "update_available": False,
        }
        for row in registry.list_installed()
        if registry.get(row["id"]) is None and uninstall_method(request, row["id"]) == "docker"
    ]
