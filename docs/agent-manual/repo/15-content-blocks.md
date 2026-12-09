# Chat content blocks

<!-- Which block kinds an agent may post, their JSON shape, and the safety rules. NOT compiled into the agent manual (it is at its size limit); read it in the repo, the way mobile/15-mobile.md is. -->

Structured message content lives in a message's `content_blocks` array (the
plain `content` string still carries the text fallback). Each block has a
`kind`; the desktop renders every known kind through the content-block renderer
registry (the renderer registry maps each kind to its component). An
unrecognized kind is not an error: it degrades to an
`unsupported block: <kind>` chip so a forward-compatible sender never breaks a
reader.

## Block kinds

| kind | shape | notes |
|---|---|---|
| `text` | `{kind, text}` | markdown-ish text |
| `thinking` | `{kind, text, collapsed?}` | collapsed by default |
| `tool_call` | `{kind, call_id, name, input_preview?, status, result_preview?}` | `status` is `running`, `done` or `error` |
| `status` | `{kind, text}` | short progress line |
| `question` | `{kind, text, options?}` | `options` are strings |
| `decision` | `{kind, decision_id}` | links a decision record |
| `code` | `{kind, code, language?}` | |
| `diff` | `{kind, diff, filename?}` | unified-diff text |
| `table` | `{kind, caption?, headers?, rows}` | `rows` is `string[][]` |
| `image` | `{kind, url, filename?, mime_type?, size?}` | click-to-load (see safety) |
| `file` | `{kind, url, filename?, mime_type?, size?}` | download link |

Example:

```json
{"content_blocks": [
  {"kind": "text", "text": "Here is the patch:"},
  {"kind": "code", "language": "python", "code": "print('hi')"},
  {"kind": "table", "headers": ["name", "size"], "rows": [["a", "1"], ["b", "2"]]}
]}
```

## Safety rules

- Links: only `http`, `https` and same-origin URLs are rendered as clickable;
  anything else is shown as plain text.
- External images are click-to-load: the browser does not fetch a remote image
  until the user taps it, so a message cannot be used to track or probe a reader.
- A malformed or unknown block renders the `unsupported block` chip, never a
  crash.
