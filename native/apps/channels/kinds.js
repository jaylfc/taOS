// SPDX-License-Identifier: AGPL-3.0-or-later
.pragma library

// The picture of a kind of channel, the same in the list, on the page and where a kind is chosen.
// Plain icons of the app set, not the services' own marks. A kind nobody drew yet is a plug.
const glyphs = { "web-chat": "message", "telegram": "send", "email": "inbox", "discord": "users",
                 "slack": "tag", "signal": "lock", "matrix": "grid", "webhook": "link" }
function glyph(kind) { return glyphs[kind] || "plug" }
