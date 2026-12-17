# Runbook: Move agent identities to another controller

**Audience:** taOS admins joining a machine that ran its own controller to the
household's controller. The first install is the controller; a later machine
that had its own controller hands its agents over, and every agent keeps its
`canonical_id` (the two-ids law: the system id is kept when an object moves),
so bus seats, taOStalk identities, grants and memory owner ids still match.

This moves **registry rows only**. Containers, memory and grants move in their
own steps.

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

## After the move

- Tokens the source signed do not verify on the controller (a different
  signing key). Rotate each agent's token on the controller
  (`POST /api/agents/registry/{id}/rotate-tokens`) and give it to the agent.
- Running the three steps again is safe: a re-export still carries each row's
  status from before the move, so the controller reports `unchanged`.

## Rollback

The source keeps every row (status `moved`, nothing deleted). Imported rows on
the controller are ordinary registry rows and can be revoked there.
