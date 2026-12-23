### Added

- **Run an agent on another machine of your cluster.** Agents whose framework signs in to its own model account (Grok Build, Kilo) can now be placed on a paired worker. In the Agents app, choose the framework and then pick a machine under "Runs on"; each machine shows its free memory, or "free memory unknown". No taOS model is chosen for such an agent: sign in from the agent's shell once it is running.
  - Command line and agent path: `taosctl agents targets`, then `taosctl agents deploy <name> --framework grok-build --on <machine>`. API: `GET /api/agents/deploy/targets` and `target_worker` on `POST /api/agents/deploy`.
  - The new container reaches the controller at its own `127.0.0.1:6969`, and uses the message bus through the controller with its own token. It needs no tailnet, tun device or hosts entry. The deploy only succeeds when the container has had an answer from the controller; otherwise the container is removed and the message says why.
  - The connection from the worker to the controller is plain http. Over your tailnet it is encrypted underneath; over a home network it is not. The tailnet address is preferred and a public address is refused. The deploy result says which address was used.
  - Deleting such an agent revokes its access first, stops its container and archives it, and tells you that the container still exists on that machine (or may still be running, if the machine cannot be reached). Permanent delete removes the container and keeps the entry if that fails. Restoring onto another machine is not supported yet.
  - A machine that cannot take a container is shown with the reason and cannot be chosen.
  - Upgrade: nothing to migrate. The worker must be able to reach the controller's address and port and must allow proxy devices for agent containers; taOS does not change that setting on a worker. Set `TAOS_CONTROLLER_CALLBACK_HOST` (an IP address) if the address picked automatically is wrong. Existing hand-made proxy devices are left alone.
  - Known limits: other frameworks still run only on the controller, because they need the taOS model gateway. Start, stop, restart and logs in the Agents app do not yet act on a container on another machine; manage it on that machine. The native desktop does not have this choice yet.

### Fixed

- A deploy that fails and then cannot remove its container now says so, instead of reporting a clean roll back.
