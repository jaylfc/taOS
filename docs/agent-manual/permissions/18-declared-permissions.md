# Declared per-agent permissions (recorded, not enforced)

Every agent can carry a declared permissions section: what it says it needs
from the machine (filesystem, network, clipboard, camera, audio). taOS records
those declarations so a later enforcement pass can act on them without a
migration. **Nothing enforces them yet.** A declared grant is a statement, not
a permission the agent actually holds: today every agent runs with its
container's full capabilities regardless of what it declares.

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

An agent's own credential (its bound local token or a registry token) is
refused with 403 on that route, exactly as the memory-read opt-in refuses one:
an agent can never rewrite the grants recorded about itself. A bad value (an
out-of-enum field or an unknown key) is rejected with 400 and never recorded.

## Where they show up

- The Agents app's agent detail has a **Permissions** tab. It shows each
  declared grant and marks a field the owner never granted as "Not declared".
  Editing it writes the whole declaration back through the route above; a
  failed save shows an error line and keeps what you typed.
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