# Creating a project

## Open the form

    taos-projects --new-project

The same as `Ctrl+Shift+N` in a running window. A second launch sends the flag to the running app. Fields by
accessibility name: Name, Short name, "Description, optional"; buttons Create project, Add elements and Cancel.
"Add elements" opens an optional second step: "Element 1 name", "Element 1 kind", "Remove element 1", "Add another
element", then "Create project and elements" or "Back".

## By route

    POST /api/projects   {"name": "...", "slug": "...", "description": "..."}

`slug` must match `^[a-z0-9][a-z0-9_-]{0,62}$` (422 otherwise). A taken name or short name answers 409 with
`field` (`name` or `slug`), `taken` and `suggestions` (free values).

The route takes a signed-in person's session. **An agent token is refused**, so an agent cannot create a project
by itself: ask the owner, or open the form for them with the flag above.

## Elements

After the project exists, each element is one call, in the order of the rows:

    POST /api/projects/<id>/elements  {"name": "...", "slug": "...", "type": "generic"}

The form's kinds are `generic`, `code`, `website`, `design`, `docs`, `marketing` and `business`. The short name is
made from the element's name (`-2`, `-3` for equal ones). The controller answers 409 `{"error"}` for a short name
the project already has or one it does not take. A refused element does not stop the others: the form stays open
with "Try again" for the missing ones and "Open project". A refused project sends no element. The route is for the
project's owner or an admin; an agent token is refused.
