### Added

- **Canvas model**: z-ordered model of all elements with x, y, w, h, rotation, z_index, kind, payload and author. Unknown kinds are kept and labelled.
- **Live stream**: canvas.element_added, canvas.element_updated carry payload.element; canvas.element_deleted carries payload.element_id. Quiet stream is not an error. After reconnect the list is fetched again.
- **Context routing**: elements follow context.elementId through the route's element_id.
- **Outline**: every element as text with kind, label and author, accessible by keyboard and screen reader.
- **Read rights**: only the owner or an administrator can read the canvas in the app; others get not found. The see and edit rights are for agents only.
- **No write requests**: this card sends no write requests to the controller.
- **Agent path**: GET /api/projects/{id}/canvas/elements and /stream; agent needs canvas_read and the member right.
- **Phone differences**: phone uses one column layout, detail opens as a bottom sheet with Back button, touch targets at least 44 px, no sideways page scroll.
- **Known limits**: web feature/ native state parity maintained; unknown kinds shown as "Unknown", never as zero. Plain words, no raw JSON, no ids as labels.
