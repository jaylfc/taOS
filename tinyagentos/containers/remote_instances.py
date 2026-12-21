"""Read-only listing of the incus instances already running on a worker.

Split out of ``tinyagentos/containers/__init__.py`` (which sits at its file-size
ratchet) so the controller can show what a join-in-place worker already runs.
The incus CLI goes through the module-level ``_run`` helper in
``tinyagentos.containers`` so ``patch("tinyagentos.containers._run")`` still
intercepts it in tests. Only read commands are ever issued.
"""
from __future__ import annotations


class RemoteInstancesError(RuntimeError):
    """The incus CLI failed or returned unparseable output (tsk-kealrh 13120).

    A failure must NOT look like "no instances": the route turns this into a
    502 with the error string, so a broken ``incus list`` is never reported as
    an empty (but successful) listing.
    """


async def _incus_remote_list() -> list[str]:
    """Return the enrolled incus remote names, running the list through _run.

    ``containers.remote_list()`` swallows a nonzero exit into ``[]``, which
    makes a FAILED remote list indistinguishable from "no enrolled remote"
    (tsk-kealrh 13120 item 2). This runs ``incus remote list`` through
    ``containers._run`` directly so the exit code is seen: a failure raises
    ``RemoteInstancesError`` (-> 502), never the "no remote" 409.
    """
    from tinyagentos import containers

    code, output = await containers._run(["incus", "remote", "list", "--format=csv"])
    if code != 0:
        raise RemoteInstancesError(f"incus remote list failed: {output[:200]}")
    names: list[str] = []
    for line in output.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        # CSV columns: NAME,URL,PROTOCOL,AUTH_TYPE,PUBLIC,STATIC,GLOBAL
        if len(parts) < 3 or not parts[0]:
            continue
        names.append(parts[0])
    return names


async def remote_list_instances(remote: str) -> list[dict]:
    """Return the instances on incus *remote* as plain dicts.

    Runs ``incus list <remote>: --all-projects --format=json`` (read-only) and
    returns one dict per instance with ``name``, ``status``, ``type``,
    ``project``, ``created_at`` and ``agent`` (the ``user.taos.agent`` config
    key when set, else ``None``).

    ``--all-projects`` (tsk-kealrh 13120 item 3): taOS agents live in the
    per-user project (e.g. ``user-999``), and without the flag ``incus list``
    only shows the ``default`` project, missing every agent container. Measured
    on the Pi controller (incus 7.7): ``incus list local: --all-projects``
    exits 0.

    A failed or unparseable ``incus list`` raises ``RemoteInstancesError`` (the
    route answers 502), so a failure is never reported as an empty listing.
    """
    import json

    from tinyagentos import containers

    code, output = await containers._run([
        "incus", "list", f"{remote}:", "--all-projects", "--format=json",
    ])
    if code != 0:
        raise RemoteInstancesError(f"incus list {remote}: failed: {output[:200]}")
    try:
        rows = json.loads(output)
    except (json.JSONDecodeError, TypeError) as exc:
        raise RemoteInstancesError(f"incus list {remote}: unparseable output: {exc}") from exc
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

    Returns ``{"error", "status"}`` on 404 (unknown worker), 409 (no enrolled
    incus remote) or 502 (the incus CLI failed or returned unparseable output),
    else ``{"worker", "instances"}`` with each instance marked ``managed`` when
    its name matches a taOS-deployed container record. Kept out of
    ``routes/cluster.py`` (which sits at its file-size ratchet) so the route
    handler stays a thin delegate. Read-only: only ``incus list`` /
    ``incus remote list`` are ever issued.

    ``managed`` is an ADVISORY name match against the taOS container records,
    not proof of ownership: verify before adopting an instance (tsk-kealrh
    13120 item 4). A worker that joined in place has no incus remote until
    tsk-yqnv6q (root helper) lands, so it answers 409 today.
    """
    if not cluster.get_worker(name):
        return {"error": f"Worker '{name}' not found", "status": 404}
    try:
        remotes = await _incus_remote_list()
    except RemoteInstancesError as exc:
        return {"error": str(exc), "status": 502}
    if name not in remotes:
        return {
            "error": f"Worker '{name}' has no enrolled incus remote",
            "status": 409,
        }
    try:
        instances = await remote_list_instances(name)
    except RemoteInstancesError as exc:
        return {"error": str(exc), "status": 502}
    from tinyagentos.agent_orphan_reconcile import _backed_container_names

    managed = _backed_container_names(config)
    for inst in instances:
        inst["managed"] = inst["name"] in managed
    return {"worker": name, "instances": instances, "status": 200}