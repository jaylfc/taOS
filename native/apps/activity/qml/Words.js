// SPDX-License-Identifier: AGPL-3.0-or-later
// Words for the numbers: pure helpers shared by the Activity pages.
.pragma library

function percent(v) { return Math.round(v) + " %" }

// MB as "4.7" or "32": gigabytes without a trailing ".0".
function gb(mb) { return (mb / 1024).toFixed(1).replace(/\.0$/, "") }

// A temperature, with a word when it matters, so it is not told by colour alone.
function temperature(t) {
    if (t === null || t === undefined) return qsTr("not known")
    return Math.round(t) + "\u00a0°C" + (t > 70 ? " " + qsTr("hot") : t > 55 ? " " + qsTr("warm") : "")
}

// Zone names are free form. A zone goes into a part's own line only when its name plainly says so; every other
// zone (and every zone that is not the hottest of its part) stays in the Temperatures line, so none is lost.
function temperatures(zones, gpuCount) {
    var out = { cpu: null, gpu: null, npu: null, rest: [] }
    var picks = { cpu: /^(cpu|soc|x86_pkg|k10temp)/i, npu: /^npu/i }
    if (gpuCount === 1)
        picks.gpu = /^gpu/i
    var used = []
    for (var part in picks) {
        var best = null
        for (var i = 0; i < zones.length; ++i) {
            if (!picks[part].test(zones[i].name)) continue
            var t = zones[i].temp_c
            if (t === null || t === undefined) continue
            if (best === null || t > best.temp_c) best = zones[i]
        }
        if (best !== null) {
            out[part] = best.temp_c
            used.push(best)
        }
    }
    for (var z = 0; z < zones.length; ++z) {
        var tz = zones[z].temp_c
        if (tz === null || tz === undefined) continue
        if (used.indexOf(zones[z]) < 0)
            out.rest.push(zones[z])
    }
    return out
}

function join(parts) { return parts.filter(function (p) { return !!p }).join(", ") }
