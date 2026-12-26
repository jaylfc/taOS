# Creating a project

## Open the form

    taos-projects --new-project

The same as `Ctrl+Shift+N` in a running window. A second launch sends the flag to the running app. Fields by
accessibility name: Name, Short name, "Description, optional"; buttons Create project, Add elements and Cancel.

## By route

    POST /api/projects   {"name": "...", "slug": "...", "description": "..."}
    POST /api/projects/<id>/elements  {"name": "...", "slug": "...", "type": "generic|code|website|design|docs|marketing|business"}
    `slug` must match `^[a-z0-9][a-z0-9_-]{0,62}$` (422 otherwise). A taken name or short name answers 409 with
    `field` (`name` or `slug`), `taken` and `suggestions` (free values).

The route takes a signed-in person's session. **An agent token is refused**, so an agent cannot create a project
by itself: ask the owner, or open the form for them with the flag above.

## Adding elements (second step)

After the project is created, elements can be added with `POST /api/projects/<id>/elements`.
Each element has `name`, `slug` (automatically made from `name`), and `type` (one of:
generic, code, website, design, docs, marketing, business).
Duplicate slugs get -2, -3 suffixes. If a name gives an empty slug, the row says
"Use at least one Latin letter or number."
Elements are sent one after another in the order of the rows.
If the project creation is refused, no elements are sent.
If an element fails, others are still sent. The form stays open with "Try again"
for the failed rows and "Open project" to open the project and close the form.

**Agents:** `taos-projects --new-project` opens the form. Fields: `projectName`, `projectSlug`,
  `projectDescription`; buttons: `createProject`, `Add elements` and `Cancel`.
The route takes a signed-in person's session. **An agent token is refused**, so an agent cannot create a project
by itself: ask the owner, or open the form for them with the flag above.
