# Creating a project

## Open the form

    taos-projects --new-project

The same as `Ctrl+Shift+N` in a running window. A second launch sends the flag to the running app. Fields by
accessibility name: Name, Short name, "Description, optional"; buttons Create project and Cancel.

## By route

    POST /api/projects   {"name": "...", "slug": "...", "description": "..."}

`slug` must match `^[a-z0-9][a-z0-9_-]{0,62}$` (422 otherwise). A taken name or short name answers 409 with
`field` (`name` or `slug`), `taken` and `suggestions` (free values).

The route takes a signed-in person's session. **An agent token is refused**, so an agent cannot create a project
by itself: ask the owner, or open the form for them with the flag above.
