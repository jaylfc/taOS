"""Read-only listing of the incus instances already running on a worker.

Split out of ``tinyagentos/containers/__init__.py`` (which sits at its file-size
ratchet) so the controller can show what a join-in-place worker already runs.
The incus CLI goes through the module-level ``_run`` helper in
``tinyagentos.containers`` so ``patch("tinyagentos.containers._run")`` still
intercepts it in tests. Only read commands are ever issued.
"""
from __future__ import annotations

import asyncio
import json


class RemoteInstancesError(RuntimeError):
    """The incus CLI failed, timed out, or returned unparseable output
    (tsk-kealrh 13120, hardened 13175).

    A failure must NOT look like "no instances": the route turns this into a
    502 with the error string, so a broken ``incus list`` is never reported as
    an empty (but successful) listing. ``containers._run`` re-raises
    ``asyncio.TimeoutError`` after killing the child, so both ``_run`` call
    sites convert it here; a timeout must also surface as 502, not a 500.
    """


async def _run_readonly(cmd: list[str]) -> tuple[int, str]:
    """Run a read-only incus command, converting a timeout to a 502 error.

    ``containers._run`` re-raises ``asyncio.TimeoutError`` after killing the
    child (it only kills orphans; it does not turn the timeout into a value).
    13175 item 2: a timeout must surface as 502 like any other incus failure,
    not escape the handler as a 500. ``CancelledError`` is left alone: that is
    a cooperative shutdown, not a failure of the incus call. Both ``_run`` call
    sites go through here so the conversion is defined once.
    """
    from tinyagentos import containers

    try:
        return await containers._run(cmd)
    except asyncio.TimeoutError as exc:
        raise RemoteInstancesError(
            f"{cmd[0]} {' '.join(cmd[1:3])} timed out"
        ) from exc


async def _incus_remote_list() -> list[str]:
    """Return the enrolled incus remote names, running the list through _run.

    ``containers.remote_list()`` swallows a nonzero exit into ``[]``, which
    makes a FAILED remote list indistinguishable from "no enrolled remote"
    (tsk-kealrh 13120 item 2). This runs ``incus remote list`` through
    ``containers._run`` directly so the exit code is seen: a failure raises
    ``RemoteInstancesError`` (-> 502), never the "no remote" 409.
    """
    code, output = await _run_readonly(["incus", "remote", "list", "--format=csv"])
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
    code, output = await _run_readonly([
        "incus", "list", f"{remote}:", "--all-projects", "--format=json",
    ])
    if code != 0 and "Certificate is restricted" in output:
        # A project-limited key may not ask for all projects: list the
        # remote's own project, the only one it can see.
        code, output = await _run_readonly(
            ["incus", "list", f"{remote}:", "--format=json"],
        )
    if code != 0:
        raise RemoteInstancesError(f"incus list {remote}: failed: {output[:200]}")
    try:
        rows = json.loads(output)
    except (json.JSONDecodeError, TypeError) as exc:
        raise RemoteInstancesError(f"incus list {remote}: unparseable output: {exc}") from exc
    if not isinstance(rows, list):
        # 13175 item 1: valid JSON that is not a list (e.g. an incus error
        # body) must not read as "no instances": that was a silent 200 [].
        raise RemoteInstancesError(
            f"incus list {remote}: expected a JSON list, got {type(rows).__name__}"
        )
    instances: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        config = row.get("config") or {}
        if not isinstance(config, dict):
            # 13175 item 3: a truthy non-dict config (string, list, ...) would
            # reach config.get() below and raise AttributeError -> 500. Reject
            # the row instead; a falsy config keeps the `or {}` default.
            raise RemoteInstancesError(
                f"incus list {remote}: instance {row.get('name', '?')!r} has a "
                f"non-dict config ({type(config).__name__})"
            )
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
    13120 item 4). 409 means only "no enrolled remote", not "join-in-place":
    the join-in-place installer enrols incus only when run with
    ``TAOS_INCUS_ENROLL=1``, and a worker enrolled that way shows only the
    instances in its taOS project.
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