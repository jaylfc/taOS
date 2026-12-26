# Projects Canvas

## What an agent can do here

The canvas feature lets agents read and manage project canvas elements through a dedicated API.

## Route

- `GET /api/projects/{id}/canvas/elements` — fetch the element list, optionally filtered by `element_id` query parameter
- `POST /api/projects/{id}/canvas/elements` — create a new element (body: `{kind, payload, author, element_id?}`)
- `PATCH /api/projects/{id}/canvas/elements` — update an existing element (path: `element_id`, body: partial update)
- `DELETE /api/projects/{id}/canvas/elements` — delete by `element_id`
- `GET /canvas/stream` — event stream for live add/update/delete events

## Body

### POST / create

```json
{
  "kind": "note"|"link"|"image"|"text"|"mermaid"|"flowchart"|"mindmap_edge",
  "payload": {"text": "..."}|{"url": "..."}|{"alt": "..."}|{"alt": "..."}|source|{"url": "..."},
  "author": "agent name or empty",
  "element_id": "optional id"
}
```

### PATCH / update

Same structure as POST, but only the fields being updated need be present.

### DELETE

No body needed; just `element_id` in the path.

## Launch flag

No special launch flag for this card. The tab stays hidden (`TabInfo.ready: false`) until a later card sets `ready: true`.

## Agent requirements

- **canvas_read** agent scope
- **member** member right on the project

## What refuses agent tokens

- Non-owner, non-admin users get `404 Not Found` when trying to read the canvas
- The see and edit rights are checked by the controller; agents without the proper rights get no data

## Known limits

- Unknown kinds are shown as "Unknown", never as zero
- Plain words, no raw JSON, no ids as labels
- Phone: one column layout, detail as bottom sheet, touch targets ≥44 px
