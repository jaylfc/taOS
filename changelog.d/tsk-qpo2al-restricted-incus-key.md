### Security
- Join-in-place workers now give the controller a restricted incus trust key limited to one incus project (default `taos`), instead of a key with full admin over every container on the machine. The joining machine creates the project if it is missing (or re-applies the settings if it exists), then issues the one-time token with `--restricted --projects <project>`. The project itself is `restricted=true`: unprivileged containers only, no nesting or low-level config, no raw device nodes, proxy and GPU devices allowed, no host path mounts unless `--incus-disk-path <prefix>` (repeatable) allow-lists them. It shares the default project's images, profiles and storage volumes. There is no unrestricted fallback: an empty project, the `default` project, or a failure to create the project refuses enrollment.

### Added
- `python -m tinyagentos.worker <controller> --join-in-place --incus-project <name>` chooses the project (default `taos`). The signed `POST /api/cluster/workers/{name}/incus-enroll` body gains an optional `incus_project`; when present the controller runs `incus remote add ... --project <name>` so deploys to that remote land in the project. Workers that omit it behave as before, so older workers still enrol. New helper `tinyagentos.containers.ensure_project(name)`.

### Upgrade notes
- Containers already in the `default` project on a joining machine are not visible to the restricted key; moving them into the project is separate adoption work. Keep `--no-incus-enroll` on machines where the controller must manage existing containers. To roll back, remove the remote on the controller and the trust entry on the machine (`incus config trust remove`), then re-join.
- Desktop and mobile: no UI change.
