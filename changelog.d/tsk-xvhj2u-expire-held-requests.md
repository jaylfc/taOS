### Fixed

- Pending agent access requests (`auth_requests`) and scope requests
  (`agent_scope_requests`) now expire after 14 days, or after
  `TAOS_AGENT_REQUEST_TTL_DAYS` when that is a positive number of days
  (a fraction such as `0.5` is allowed; a blank, non-numeric, zero, or
  negative value stays at 14 days so a bad setting cannot wipe the queue).
  The sweep runs when a request is listed, created, polled, approved, or
  denied; each store is swept independently (a scope-store failure cannot
  block auth intake or token pickup) and each row is expired under the same
  per-request approval lock approve/deny/use-existing hold, so expiry cannot
  interleave with an in-flight approval. Expiring an auth request also
  supersedes its linked pending `project_create` Decision, and answering such
  a Decision after the linked request expired is refused with 409 instead of
  recording an approval that creates nothing. A TTL value that cannot be
  represented as a timedelta or subtracted from now keeps the 14-day default
  instead of raising. BusGate clears a saved scope request whose status is
  `expired` and files a fresh one on the next check. An expired row leaves
  the pending list in Decisions and the bell
  (its notification is archived), `decided_by` is `expiry`, and approve or
  deny answers 409 `request is already 'expired'` without minting an identity
  or writing a grant. A `created_ts` that cannot be parsed stays pending.
  Expired rows no longer hold the pending caps (5 access requests per
  identity and framework, 10 scope requests per agent). Rows are kept, not
  deleted, and `expired` is not a new public status filter.
  When a pending access request's name is already an active agent (matched
  the same way approve matches, so `@taOS-dev` still finds the internal row),
  `GET /api/agents/auth-requests` sets `existing_agent` with the agent's
  canonical id, handle, display name, origin, a plain explanation, and the
  actions `add_to_project` and `deny` (`existing_agent` is null when the name
  is free). The desktop Decisions card shows that sentence and offers
  "Add {name} to the project" or Deny, and it does not offer Allow, because
  Approve was returning 409 for the two requests that had been pending since
  October 2026 (`@taOSmobile-dev`, `@taOS-dev`) while the desktop only said
  it could not record the action. Add calls
  `POST /api/agents/auth-requests/{id}/use-existing` with the project, the
  requested scopes (a subset is allowed, a wider set is not), the canonical
  id of the agent the card showed, and (when replacing an expired grant
  bound with no new duration) `renew: true`. That route is admin-only and
  holds the same per-request lock as approve. It adds the EXISTING agent to
  the project and then marks the still-pending request refused, without
  minting a token or changing the agent's origin, so the external poller is
  not told it was accepted and is not given the token. If the add fails or
  a deny/expiry wins first, any partial grants/membership are rolled back
  and the request stays pending (or becomes refused for the winning deny) so
  the operator can retry. The held card shows the scopes, duration and
  resolved project name before Add, keeps a project picker when the requested
  project does not resolve, offers Retry when projects fail to load, and
  always submits the displayed agent's canonical id (a changed holder is
  409). A proven same-origin request for a project-scoped grant keeps the
  normal Allow/Deny card because approve can reuse its identity; only genuine
  collisions use the held-handle card. An expired existing grant for the
  exact scope/project is refused with a message to pass `renew: true` rather
  than silently preserving the dead bound.
  Approve of a foreign origin still 409s with "different origin" and
  "pick a different identity_claim", and still does not mention assign-agent.
  The desktop Decisions answer and note errors now show the server's
  sentence: a string `detail`, otherwise a string `error` (so
  "already answered or not pending" is shown instead of
  "Could not record answer."), otherwise the messages in a FastAPI `detail`
  list. The Qt Decisions app already showed that controller sentence and is
  not changed here.

Further review hardening:

- Request/approval locks are reference-counted across holders and waiters, so a
  cancelled expiry waiter can never unregister a lock an approval still holds.
  Project assignment writes are serialised per canonical identity across
  use-existing, direct assignment and approval scope writes.
- Scope approval preflights expired project-bound grants before committing any
  scope and rolls back partial writes on failure. The held-handle card offers an
  explicit renew confirmation that sends `renew: true` after the server's 409.
- `set_decision` no longer awaits after its commit (a post-commit read failure
  cannot make callers roll back a completed refusal), project_create cleanup
  retires only still-pending Decisions, and its side effects are serialised with
  expiry.

