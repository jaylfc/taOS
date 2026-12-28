### Fixed

- Activity, Cluster, Agents, the Store, the deploy wizard and the model lists now call each machine by its real name. The controller is shown with its own name and the label "Controller", never "local" or "This device" on another computer, and "this computer" appears, beside the name, only on the computer you are signed in on through your taOS computer sign-in or at the controller's own screen. In an ordinary browser only names are shown.

### Added

- A signed-out caller of the open workers list is sent none of the new identity fields.
- Every API row that names a machine also carries `device_id`, `device_name` and `is_controller`; `GET /api/cluster/this-computer` says which computer a session was signed in on (display only). `"local"` is still accepted everywhere it was. A computer that is paired again counts as a new computer.
- Settings backups include `controller-id`, so a restore keeps the controller's identity. To name the controller, set `server.name` in the configuration; otherwise its short host name is shown.

### Upgrade notes

- Sessions signed in before the update are not marked, so "this computer" appears after the next sign-in (desktop sessions renew by themselves). No migration or manual step. Rolling back leaves an extra `controller-id` file, which older versions ignore.
- A token that may only read the cluster's status is not sent machine ids. A machine that cannot be identified is shown as unknown, and the list or live feed carries on.
- An agent deployed to a worker is listed on that worker in the resources view, and a worker paired earlier as "local" or "controller" is never mistaken for the controller.
- Computers whose routing names are alike stay apart: in the Cluster resources table each row shows its own computer, and the Worker filter lists both names. The agent wizard names a worker called "local" instead of taking it for the controller, and an agent placed on a worker called "controller" or "host" is shown on that worker.
- Two model programs without a name on one worker each keep their own state in the resources view; before, both showed the state of the last one.
