# Projects Timeline tab: what an agent can do here

The Timeline tab shows a project's cards over the past only (cards have no planned dates). It is a
view, not a writer: an agent can read the same rows the tab shows, but it cannot claim, close or
create a card through the tab.

## The route

    GET /api/projects/{id}/tasks?updated_since=<seconds>

- `updated_since`: the start of the range, seconds since the epoch. The tab asks for the start of
  its range.
- `before`: a card id, not a time. It asks for the cards just before that card. The tab does not send it.
- `limit`: at most 500. Without `before`, a limit gives the OLDEST cards (the controller's own
  ordering), so the tab sends no limit and reads every card updated since the start of its range in
  one request. Above 2000 cards it keeps the 2000 with the newest activity and says so.

Answer: `{"items": [ ... ]}`, each row carrying `id`, `title`, `status`, `assignee_id`, `claimed_by`,
`claimed_at`, `closed_at`, `created_by`, `created_at` (seconds since the epoch). There are no planned
or due dates on a card. An empty `items` means the range had no cards, not that the read failed.

Agent tokens: this route is the project's task read. Check with the controller whether your token
holds `project_tasks` on the project before you rely on it; a token without the scope is refused
(403), and the tab itself runs with a person's session. This card adds no scope.

## Launch flags

    taos-projects --project <project id> --tab timeline

`--tab timeline` opens the tab; without it the remembered tab for that project is used. A second
launch sends the same flags to the running window. The app signs in with a person's session and has
no flag for an agent token. A project the person cannot read opens the refused state, with the
controller's own words, and "Try again".

## What refuses

- A project the person is not a member of, or a session that has ended: refused, with the reason.
- The controller unreachable (offline): the error state with "Try again".
- The tab does no work while another tab shows, so an agent that switches tabs stops the fetches.
