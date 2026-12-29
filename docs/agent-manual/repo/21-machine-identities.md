# Which machine is meant

Rows about a machine carry `device_id`, `device_name` and `is_controller`.

- Say the machine's `device_name`. For the controller add "Controller".
- `"local"` as a routing key (`target_remote`, a placement, the `node` of a
  browser profile) means the controller. Send it as before; never show it to a
  person. A field that holds a name to show, such as `node` in the lock feed or
  `device_name`, is shown as it is, also when a machine is really called `local`.
- A worker paired before the name was reserved may be called `local` or
  `controller`. A row with `is_controller: false` is a worker, whatever its name.
- Compare `device_id`, not names: a worker may be named like the controller.
- "This computer" is said only for the row whose `device_id` equals the one from
  `GET /api/cluster/this-computer`, and only when both are known: two `null`s are
  not a match. An agent's own credential gets `null` there, and so does a model
  on a backend whose machine is not known.

Routes and rules: `docs/agent-coordination.md`, "Machine identities".
