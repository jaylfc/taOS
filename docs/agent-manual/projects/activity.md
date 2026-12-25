# A project's activity

    taos-projects --project <id> --tab activity

The Activity tab lists what happened in the project, newest first, under a heading per day ("Today", "Yesterday",
then the date). A row says who ("You" for the signed-in person, the name the agent registry gives,
"A project member" for a member without a name there, "Unknown" for anyone else; never an id), what in plain words,
the time, and for a card the board knows, the card's title. A row about a card opens that card on the board; a row
without a card cannot be pressed. Two drop-downs above the list keep one person (by actor id) or one kind of entry.

    GET /api/projects/{id}/activity?limit=<n>    {"items": [{id, project_id, actor_id, kind, payload, created_at}]}
                                                 newest first; the controller clamps limit to 1..500

The tab asks for 100 entries first; Load more asks for 250, then 500, and then says it shows the latest 500. It asks
once each time the tab comes on screen, then again only when the board hears a change to the project's cards, at
most once every two seconds, and asks nothing while another tab shows. Names come from `GET /api/projects/{id}/members` and
`GET /api/agents/registry`.

Session only: the route answers the project's owner or an admin (anyone else gets 404). No agent grant reaches it
(auth_middleware keeps /activity off the agent task routes).

On screen, by accessibility tree: the pane "Project activity", the drop-downs "Show activity by" and "Show activity of
kind", a heading per day, one list item per entry ("<person>: <what>" or "<person>: <what>, <card title>"), and the
button "Load more activity".

## Known limits

- While the tab is on screen, an entry that changes no card (a member added, a list or element change) shows on the
  next card change or when the tab is opened again.
- Another person of the project reads "A project member": no controller route gives a person's name yet.
- Kinds the controller logs that this tab does not know read as their name with dots turned into spaces.
