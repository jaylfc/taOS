### Fixed

- Pending agent access requests (`auth_requests`) and scope requests
  (`agent_scope_requests`) now expire after 14 days, or after
  `TAOS_AGENT_REQUEST_TTL_DAYS` when that is a positive number of days
  (a fraction such as `0.5` is allowed; a blank, non-numeric, zero, or
  negative value stays at 14 days so a bad setting cannot wipe the queue).
  The sweep runs when a request is listed, created, polled, approved, or
  denied. An expired row leaves the pending list in Decisions and the bell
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
  `POST /api/agents/auth-requests/{id}/use-existing` with the project and the
  requested scopes (a subset is allowed, a wider set is not). That route is
  admin-only and holds the same per-request lock as approve. It marks the
  still-pending request refused before it adds the EXISTING agent to the
  project, without minting a token or changing the agent's origin, so the
  external poller is not told it was accepted and is not given the token.
  If a deny, an expiry, or another decision wins first, the route returns
  409 and leaves that agent's project access unchanged. If the add itself
  fails after the request was claimed, the request stays refused and no
  token is issued; add the agent from the project instead of retrying this
  request.
  Approve of a foreign origin still 409s with "different origin" and
  "pick a different identity_claim", and still does not mention assign-agent.
  The desktop Decisions answer and note errors now show the server's
  sentence: a string `detail`, otherwise a string `error` (so
  "already answered or not pending" is shown instead of
  "Could not record answer."), otherwise the messages in a FastAPI `detail`
  list. The Qt Decisions app already showed that controller sentence and is
  not changed here.
