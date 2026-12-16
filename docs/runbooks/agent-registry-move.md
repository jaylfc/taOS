# Runbook: Move agent identities to another controller

**Audience:** taOS admins joining a machine that ran its own controller to the
household's controller. The first install is the controller; a later machine
that had its own controller hands its agents over, and every agent keeps its
`canonical_id` (the two-ids law: the system id is kept when an object moves),
so bus seats, taOStalk identities, grants and memory owner ids still match.

Steps 1 to 3 move **registry rows only**. Step 4 (adopt) gives a moved agent
its config entry, credentials signed by the controller, and its memory grants.
Containers, memory contents and other grants move in their own steps.

## What you need

- `taosctl` with the host local token on the source machine, and an admin
  token for the controller (`--url` / `--token`, or `TAOS_URL` / `TAOS_TOKEN`).
- The controller's address, for example `http://<controller>:6969`.

## Steps

1. **Export on the source machine** (writes a 0600 file):

       taosctl agent-registry export --source <source-name> --out registry-export.json

   Every `agent_registry` and `agent_sponsorship` row is included, with a
   format `version`. `--source` is recorded on the controller as where each
   row came from (default: the host name).

2. **Import on the controller:**

       taosctl --url http://<controller>:6969 --token <admin-token> \
         agent-registry import registry-export.json --result-out import-result.json

   Each row comes back with an outcome:

   | outcome | meaning |
   |---|---|
   | `imported` | inserted with the same canonical_id and handle |
   | `unchanged` | already there with identical fields (re-runs are a no-op) |
   | `skipped_inactive` | status is not `active`; add `--include-inactive` to take it |
   | `skipped_moved` | the row was already marked moved on the source |

   If any row clashes, the import answers **409 and writes nothing**. The
   message lists each clash: a canonical_id that already exists with different
   fields (the fields are named), a handle held by another active agent on the
   controller, or a sponsorship that differs. A handle is never renamed or
   reassigned to make an import fit; resolve the clash (for example retire the
   other agent) and run the import again.

   User ids are local to the machine that minted them. To give every imported
   row an owner on the controller, add `--owner-user-id <user id on the
   controller>`.

3. **Mark the rows moved on the source machine:**

       taosctl agent-registry mark-moved --controller http://<controller>:6969 \
         --result import-result.json

   Only rows the controller now holds (`imported` or `unchanged`) are marked.
   They get status `moved` and point at the controller: the source no longer
   serves them (their tokens stop working there, handle lookups skip them) and
   `GET /api/agents/registry/{id}` answers `410` with `moved_to`.

4. **Adopt each agent you want to run on the controller** (admin, on the
   controller). An imported row alone is not listed anywhere: the Agents app
   and taOStalk list config agents. Adopt makes the agent a config agent with
   its `canonical_id` unchanged:

       taosctl --url http://<controller>:6969 --token <admin-token> \
         agent-registry adopt <canonical_id> --name <name> --model <model> \
         --result-out adopt-<name>.json

   In one step it writes the config entry with `registry_canonical_id` already
   set (so the start-up owner migration keeps the id and never mints a new
   one), mints a registry JWT signed by the controller, the per-agent local
   token and an LLM key, and adds the memory grants a deploy adds
   (`memory_read`, and `memory:shelf` on the agent's own shelf unless
   `--memory-mode framework`), and creates its Messages DM channel. Only a
   row whose origin is `taos-deployed` can be adopted. Options: `--display-name`, `--framework`
   (default: the row's), `--fallback-model` (repeatable), `--memory-plugin`,
   `--memory-mode`, `--soul-md-file`, `--agent-md-file`, `--host`.

   The three secrets are in the answer **once**: `token` (the registry JWT,
   for `TAOS_AGENT_TOKEN`), `local_token` (`TAOS_LOCAL_TOKEN`) and `llm_key`
   (`LITELLM_API_KEY` / `OPENAI_API_KEY`). With `--result-out` they go to a new
   0600 file (an existing file is refused before anything is asked) and only a
   summary is printed. The file is created before the request, so an
   unwritable path fails before anything is adopted. Put the secrets into the
   agent's container and delete the file. A second adopt is refused, so keep
   the file until the agent works: if the JWT is lost, `rotate-tokens` issues
   a new one; the local token and LLM key are not re-issued by adopt.
   Do not run `rotate-tokens` after adopt otherwise: it supersedes the JWT
   adopt returned.

   Adopt answers, and changes nothing, when:

   | answer | why |
   |---|---|
   | 404 | the canonical_id is not in this controller's registry |
   | 409 | the row was registered here, not imported; its origin is not `taos-deployed`; it is not `active`; it was already adopted; a config or archived agent already holds it; the name is held by a config agent, another active agent's handle or another agent's id slug; or the owner is not a user here (import again with `--owner-user-id`) |
   | 422 | the name is not a lowercase slug (it is never renamed to fit) or the memory plugin and mode do not match |
   | 403 | the caller is not an admin (an agent's own token is refused too) |

   A row imported without an owner gets the admin who adopts it. If any write
   fails part way, everything adopt wrote is undone and the same command can
   be run again. Each adoption leaves a governance audit event
   (`adopt-moved`, with the actor, name and source machine, no secrets).

## After the move

- Tokens the source signed do not verify on the controller (a different
  signing key). An adopted agent already has a controller-signed token from
  step 4. For a row you did not adopt, rotate its token on the controller
  (`POST /api/agents/registry/{id}/rotate-tokens`) and give it to the agent.
- Never create a moved agent with `POST /api/agents` or a deploy: those mint a
  new canonical id (at the next controller start for `POST /api/agents`).
- Running the three steps again is safe: a re-export still carries each row's
  status from before the move, so the controller reports `unchanged`.

## Rollback

The source keeps every row (status `moved`, nothing deleted). Imported rows on
the controller are ordinary registry rows and can be revoked there. An adopted
agent is an ordinary config agent: archive or delete it through the Agents app
or `taosctl agents`, then revoke the row.
