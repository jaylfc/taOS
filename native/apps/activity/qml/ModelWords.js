// SPDX-License-Identifier: AGPL-3.0-or-later
// What a loaded model does now, and what a running job is, in words.
.pragma library

// A request that started more than this long ago without a finish was lost, not running.
var kStale = 600

function isAnswering(state, now) { return !!state && state.open > 0 && now - state.since < kStale }

function answering(models, states, now) {
    var seen = {}, n = 0
    for (var i = 0; i < models.length; ++i) {
        var name = models[i].name
        if (!seen[name] && isAnswering(states[name], now))
            ++n
        seen[name] = true
    }
    return n
}

function ago(seconds) {
    if (seconds < 60) return qsTr("under a minute")
    if (seconds < 3600) return qsTr("%1 min").arg(Math.floor(seconds / 60))
    return qsTr("%1 h").arg(Math.floor(seconds / 3600))
}

// The line under a loaded model: only what is known about it.
function doing(model, states, now) {
    var s = states[model.name], parts = []
    if (isAnswering(s, now)) {
        parts.push(qsTr("Answering"))
    } else {
        if (model.purpose) parts.push(model.purpose)
        if (s && s.last > 0) parts.push(qsTr("idle for %1").arg(ago(Math.max(0, now - s.last))))
    }
    if (s && s.rate > 0) parts.push(qsTr("last answer %1 tokens a second").arg(Math.round(s.rate)))
    if (model.host && model.host !== "controller") parts.push(qsTr("on %1").arg(model.host))
    if (parts.length === 0 && model.backend) parts.push(model.backend)
    return parts.join(", ")
}

function job(capability) {
    var c = String(capability || "").toLowerCase()
    if (c.indexOf("image") >= 0) return { text: qsTr("Making a picture"), glyph: "image", hue: "orange" }
    if (c.indexOf("embed") >= 0) return { text: qsTr("Reading into memory"), glyph: "book", hue: "green" }
    if (c.indexOf("chat") >= 0 || c.indexOf("llm") >= 0) return { text: qsTr("Answering a chat"), glyph: "message", hue: "blue" }
    return { text: capability || qsTr("A job"), glyph: "play", hue: "orange" }
}
