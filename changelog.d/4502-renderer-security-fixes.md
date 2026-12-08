### Fixed

- Chat attachment and media rendering is URL-safe: agent-supplied file URLs only become links for http, https and same-origin relative URLs (javascript:, data:, vbscript: and protocol-relative URLs render as plain text), external image URLs are click-to-load instead of loading immediately (no viewer-IP leak to the image host), and malformed diff or table blocks render an unsupported-block chip instead of crashing the chat.
