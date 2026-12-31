// SPDX-License-Identifier: AGPL-3.0-or-later
.pragma library

// The one line under an app's name: the plain summary when the entry has one, else the curated tagline, else the
// description, always as a single line (the text that shows it ends it in an ellipsis).
function line(e) {
    if (!e) return ""
    return String(e.summary || e.tagline || e.description || "").replace(/\s*\n\s*/g, " ").trim()
}

// Where an app of the list comes from, for the small line below; empty when nothing is known.
function source(e, webApp, controller) {
    if (!e) return ""
    if (e.kind === "webapp") return webApp
    if (e.kind === "sysapp") return e.sourceLabel
    if (e.kind === "containerapp") return String(e.sourceVersion).toLowerCase() === "debian" ? "Debian" : String(e.publisher || "").trim()
    return e.kind === "app" || e.kind === "agent" ? controller : ""
}
