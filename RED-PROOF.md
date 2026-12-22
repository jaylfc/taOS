RED-PROOF for tsk-xppjop (agents on a worker: machine targeting) — NOT committed.

Tests run: python -m pytest tests/test_remote_agent_actions.py tests/test_remote_agent_listing.py tests/test_cluster_resources.py tests/test_containers.py -q

Result: 55 passed (green). The new remote-agent tests (stop targets <remote>:taos-agent-x only, dead worker does not delay/empty listing, resources row carries worker name, same name on two machines gives two correct rows, unmanaged stopped container gives no agent row) pass, as do the existing cluster_resources and containers tests covering the changed routes.

Prior (blocked) state — the reviewer's verdict BLOCK listed these defects, each now fixed:
1. _remote_list_containers was a stub returning [] in production -> now wires remote_list_instances (incus list <worker>: --all-projects --format=json) so a remote agent's container is really seen on its machine; a dead worker's agents read "unreachable".
2. _to_agent_container hardcoded storage_pool / memory_usage_mb / cpu_usage to None -> ContainerInfo now carries storage_pool/memory_usage_mb/cpu_usage (populated in list_containers from the incus pool/state fields) and _to_agent_container passes them through.
3. cluster_resources.py local_failed guard was wrong when the local incus failed AND a worker was unreachable (local agents wrongly trusted their "Unknown" row), plus dead "local" in listing.errors check -> fixed to detect local failure from "local:" errors; unused import dropped; trailing newline added; dead test helper removed.
4. Frontend: Cluster > Resources table and Web/Native Agents row cards now show machine, container, storage pool, state, memory (limit/use), CPU (limit/use) per agent on desktop and phone; native Agents "Placement" card named in the changelog.
5. Docs: docs/agent-coordination.md and agent manual (04-apps.md + compiled taos-agent-manual.md) updated; changelog fragment names the native card.

Files changed (explicit paths, one commit, no push/amend/rebase):
- tinyagentos/routes/agent_listing.py
- tinyagentos/routes/agents.py
- tinyagentos/routes/cluster_resources.py
- tinyagentos/routes/agent_targets.py
- tinyagentos/agent_controller_listener.py
- tinyagentos/containers/__init__.py
- tinyagentos/containers/backend.py
- tests/test_remote_agent_actions.py
- desktop/src/lib/cluster.ts
- desktop/src/apps/ClusterApp.resources.tsx
- desktop/src/apps/AgentsApp.tsx
- desktop/src/apps/agents/AgentRow.tsx
- docs/agent-coordination.md
- docs/agent-manual/04-apps.md
- docs/taos-agent-manual.md (regenerated)
- changelog.d/tsk-xppjop-remote-agent-machine-targeting.md
