// SPDX-License-Identifier: AGPL-3.0-or-later
// Number and time words for the board. Unknown (negative) is "Not available", never 0.
.pragma library

function bytes(b) {
    if (b === undefined || b < 0) return qsTr("Not available")
    var u = ["B", "KB", "MB", "GB", "TB", "PB"], i = 0
    while (b >= 1000 && i < 5) { b /= 1000; i++ }
    return b.toFixed(b < 10 && i > 0 ? 1 : 0) + " " + u[i]
}
function pct(v) { return (v === undefined || v < 0) ? qsTr("Not available") : Math.round(v) + "%" }
function ago(secs) {
    if (secs === undefined || secs < 0) return ""
    if (secs < 60) return qsTr("just now")
    if (secs < 3600) return qsTr("%1 min ago").arg(Math.floor(secs / 60))
    if (secs < 86400) return qsTr("%1 h ago").arg(Math.floor(secs / 3600))
    return qsTr("%1 d ago").arg(Math.floor(secs / 86400))
}
function since(epoch) { return epoch > 0 ? ago(Date.now() / 1000 - epoch) : "" }
function uptime(secs) {
    if (secs === undefined || secs < 0) return qsTr("Not available")
    var d = Math.floor(secs / 86400), h = Math.floor((secs % 86400) / 3600), m = Math.floor((secs % 3600) / 60)
    if (d > 0) return qsTr("up %1 d %2 h").arg(d).arg(h)
    if (h > 0) return qsTr("up %1 h %2 min").arg(h).arg(m)
    return qsTr("up %1 min").arg(m)
}
function cap(s) { return s.length ? s.charAt(0).toUpperCase() + s.slice(1) : s }
