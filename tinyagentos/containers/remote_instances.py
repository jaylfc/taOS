"""Read-only listing of the incus instances already running on a worker.

Split out of ``tinyagentos/containers/__init__.py`` (which sits at its file-size
ratchet) so the controller can show what a join-in-place worker already runs.
The incus CLI goes through the module-level ``_run`` helper in
``tinyagentos.containers`` so ``patch("tinyagentos.containers._run")`` still
intercepts it in tests. Only read commands are ever issued.
"""
from __future__ import annotations


async def remote_list_instances(remote: str) -> list[dict]:
    """Return the instances on incus *remote* as plain dicts.

    Runs ``incus list <remote>: --format=json`` (read-only) and returns one dict
    per instance with ``name``, ``status``, ``type``, ``project``, ``created_at``
    and ``agent`` (the ``user.taos.agent`` config key when set, else ``None``).
    An empty list means "no instances" or "the remote cannot be reached"; the
    caller decides whether that is an error.
    """
    import json

    from tinyagentos import containers

    code, output = await containers._run([
        "incus", "list", f"{remote}:", "--format=json",
    ])
    if code != 0:
        containers.logger.error("incus list %s: failed: %s", remote, output[:200])
        return []
    try:
        rows = json.loads(output)
    except (json.JSONDecodeError, TypeError):
        containers.logger.error("incus list %s: unparseable output", remote)
        return []
    instances: list[dict] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        config = row.get("config") or {}
        instances.append({
            "name": row.get("name", ""),
            "status": row.get("status", ""),
            "type": row.get("type", ""),
            "project": row.get("project", ""),
            "created_at": row.get("created_at", ""),
            "agent": config.get("user.taos.agent"),
        })
    return instances


async def list_worker_instances(cluster, config, name: str) -> dict:
    """Build the ``/api/cluster/workers/{name}/instances`` response body.

    Returns ``{"error", "status"}`` on 404 (unknown worker) or 409 (no enrolled
    incus remote), else ``{"worker", "instances"}`` with each instance marked
    ``managed`` when its name matches a taOS-deployed container record. Kept out
    of ``routes/cluster.py`` (which sits at its file-size ratchet) so the route
    handler stays a thin delegate. Read-only: only ``incus list`` /
    ``incus remote list`` are ever issued.
    """
    if not cluster.get_worker(name):
        return {"error": f"Worker '{name}' not found", "status": 404}
    from tinyagentos.containers import remote_list

    remotes = await remote_list()
    if not any(r["name"] == name for r in remotes):
        return {
            "error": f"Worker '{name}' has no enrolled incus remote",
            "status": 409,
        }
    instances = await remote_list_instances(name)
    from tinyagentos.agent_orphan_reconcile import _backed_container_names

    managed = _backed_container_names(config)
    for inst in instances:
        inst["managed"] = inst["name"] in managed
    return {"worker": name, "instances": instances, "status": 200}