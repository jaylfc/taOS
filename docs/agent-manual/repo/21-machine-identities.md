# Which machine is meant

Rows about a machine carry `device_id`, `device_name` and `is_controller`.

- Say the machine's `device_name`. For the controller add "Controller".
- `"local"` in `worker`, `node` or `target_remote` means the controller. Send it
  as before; never show it to a person.
- Compare `device_id`, not names: a worker may be named like the controller.
- "This computer" is said only for the row whose `device_id` equals the one from
  `GET /api/cluster/this-computer`. An agent's own credential gets `null` there:
  an agent does not sit at a computer.

Routes and rules: `docs/agent-coordination.md`, "Machine identities".
