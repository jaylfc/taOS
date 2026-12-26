# Projects: Canvas tab

Not built yet. This folder is where it goes: the project's shared canvas.

`TabInfo.qml` has `ready: false`, so the tab does not show. The card that builds it adds its engine under `src/`,
its fake and test under `tests/`, lists them in `tab.cmake`, sets `ready: true` and rewrites this file.
The rules every tab follows are in [native/README.md](../../../README.md#projects-tabs).

## Viewing

The canvas displays project elements in z order with kind, label and author. Unknown kinds are kept and labelled. Accessible by keyboard and screen reader. Only the owner or an administrator can read it; others get not found.

## Editing

*(for later cards)*

## Shapes

*(for later cards)*

## Pictures

*(for later cards)*

## Copies

*(for later cards)*

### Routes

- `GET /api/projects/<id>/canvas/elements` - fetch the element list (optionally filtered by element_id)
- `POST /api/projects/<id>/canvas/elements` - create a new element (owner/admin only)
- `PATCH /api/projects/<id>/canvas/elements` - update an existing element (owner/admin only)
- `DELETE /api/projects/<id>/canvas/elements` - delete an element (owner/admin only)
- `GET /canvas/stream` - event stream for live changes

### Parity table

| Web feature | Native state | Note |
|-------------|-------------|------|
| Canvas element list | implemented | z-ordered, kind/label/author |
| Canvas live stream | implemented | element_added, element_updated, element_deleted |
| Canvas element create | not yet | owner/admin only |
| Canvas element update | not yet | owner/admin only |
| Canvas element delete | not yet | owner/admin only |

### Keys

- `canvas_read` - agent scope to read the canvas
- `member` - member right required for agent token

### Known limits

- Unknown kinds are shown as "Unknown", never as zero
- Plain words, no raw JSON, no ids as labels
- Phone: one column, detail as bottom sheet, touch targets ≥44 px
