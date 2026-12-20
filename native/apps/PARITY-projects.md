# Projects: parity with the web app (first cut)

Web source: `desktop/src/apps/ProjectsApp/` on dev. Native: `native/apps/projects/`. This is the first cut from the
port spec: the board and the card. Rows marked "later" are named cuts, not linked to a web page.

| Web feature | Native | Notes |
|---|---|---|
| Project list | first cut | Sidebar with open and in-progress counts (from the aggregate route), cached for offline start |
| My work (aggregate) | first cut | Cards held by or assigned to the signed-in person, across projects |
| Kanban columns | first cut | Ready, In progress, Done with true counts; Done shows the newest 50 and grows by 50 |
| Lanes (assignee, parent, label, priority) | first cut | Collapsible lanes, the three columns inside each |
| Card tile (labels, priority, holder, strikes, blocked) | first cut | Priority has a shape; holder avatar without the device tag (later) |
| Card detail | first cut | Inspector beside the board; full-screen sheet on a phone |
| Edit title and body | first cut | In place, with "changed by someone else" notice (Show theirs, Keep mine) |
| Labels, priority, assignee edit | later | Labels and priority are set when a card is created; assignee change is session only on the controller |
| Create card | first cut | Title, description, priority, labels |
| Claim, release, close, reopen | first cut | Optimistic; the controller's refusals show on the tile in plain words. Reopen is offered (the web board blocks it) |
| Unquarantine | first cut | From the needs-attention tray (lead only on the controller) |
| Drag and drop between columns | first cut | Desktop; the same moves are in the move menu and on the keyboard |
| Checklist | first cut (read, add) | Ticking and verifying is done by agents; the controller has no tick route for a person |
| Comments | first cut | Markdown subset (no images), composer |
| Relationships | first cut (read) | Parent chain and children as links; adding a relationship is later |
| Activity and strikes | first cut | Card activity from the project feed, strike count and last failed step |
| Filters and search | first cut | Holder, labels, priority, free text; jump to a card with Ctrl+K |
| Live updates | first cut | One event stream per open project; refetch on every reconnection |
| Offline | first cut | Last good board per project, read only, with its time; discarded on sign-out |
| Needs-attention tray | first cut | Quarantined and parked cards |
| Timeline view | later | |
| Canvas, elements, routines, lists, notes | later | |
| Members list, remove member | first cut | Name, handle, kind and registry status; removal asks first. Owner and admins only, as on the controller |
| Invite an agent (link and PIN), open invites, revoke | first cut | Kind agent or cloud agent, name for the agent, expiry, let it in or ask me first; link and PIN shown once with Copy. The scope picker and check-in interval of the web dialog are not offered (web defaults are sent; the controller picks the interval per kind) |
| Lead picker, rename, canvas permission per member, add an existing agent, project settings | later | |
| Doc review, community view, project files, embedded chat | later | |
| Per-page paging of cards (`limit`, `before`, `updated_since`, counts) | later | Needs the controller paging route; today the whole list is fetched and Done is windowed in the app |
| Device tag on held cards | later | Needs the agents list joined to the holder |
| Swipe actions on a phone tile | later | Long press and the dots open the move menu |
