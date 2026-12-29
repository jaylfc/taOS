// SPDX-License-Identifier: AGPL-3.0-or-later
.pragma library

// The one line under an app's name: the plain summary when the entry has one, else the curated tagline, else the
// description, always as a single line (the text that shows it ends it in an ellipsis).
function line(e) {
    if (!e) return ""
    return String(e.summary || e.tagline || e.description || "").replace(/\s*\n\s*/g, " ").trim()
}
