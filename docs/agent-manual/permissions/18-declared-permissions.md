# Declared per-agent permissions (recorded, not enforced)

Every agent can carry a permissions record: what its owner grants it on the
machine (filesystem, network, clipboard, camera, audio). taOS keeps the record
so a later enforcement pass can act on it without a migration. **Nothing
enforces it yet:** today every agent runs with its container's full
capabilities, whatever the record says.

This page is NOT compiled into the agent manual (`permissions/` is outside the
build glob, like `mobile/` and `repo/`, because the compiled manual is at its
size limit). Read it in the repo.

## What the fields mean

- `filesystem`: `read`, `write`, or `none`.
- `network`: `allow`, `deny`, or `allowlist`. With `allowlist`, a
  `network_allowlist` lists the hostnames the agent may reach.
- `clipboard`, `camera`, `audio`: `yes` or `no`.

A field the agent never declared stays undeclared. The record stores only the
fields that were actually sent; it never fills an undeclared field in with a
default grant. So a declaration of just `{"filesystem": "read"}` records
filesystem=read and nothing else -- network, clipboard, camera and audio stay
undeclared, not "allow"/"yes".

## Who may record them

The record is what the OWNER grants, not what an agent declares. Only a
signed-in person who owns the agent (or an admin) may write its declarations,
through:

    PUT /api/agents/{name}/declared-permissions

An agent's own credential never writes the record. A bound local token is
refused with 403, exactly as the memory-read opt-in refuses one. A registry
token on its own is refused with 401: this route does not accept registry
tokens at all. A bad value (an out-of-enum field or an unknown key) is rejected
with 400 and never recorded. If the config file cannot be written, the request
fails and the previous declaration normally stays in place. After such a
failure read the declaration again before you rely on it: in rare cases the new
one was already saved.

## Where they show up

- The Agents app's agent detail has a **Permissions** tab. It shows each
  declared grant and marks a field the owner never granted as "Not declared".
  Editing it writes the whole declaration back through the route above; a
  failed save shows an error line and keeps what you typed. The network
  allowlist is edited one entry per line, and a recorded list is kept when you
  change something else, even if no network grant is declared.
- `GET /api/agents` returns each agent's recorded `permissions` object (only
  the fields that were declared).
- A catalog manifest may carry a `permissions` section with the same shape
  (`scripts/manifest.schema.json`, `$defs.AgentPermissions`), so a manifest can
  declare its grants too. The schema carries no defaults: an undeclared field
  is not a grant.

## Enforcement is a later decision

Recording is deliberately separate from enforcing. There is no code path that
reads these declarations to allow or deny an agent action, and the test suite
pins that absence. Enforcement is a later card with its own decision; when it
lands, it will read exactly these recorded grants.
