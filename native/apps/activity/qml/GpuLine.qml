// SPDX-License-Identifier: AGPL-3.0-or-later
// One graphics card: load and graphics memory as the controller reports them for that card.
import QtQuick
import Taos.Apps 1.0
import "Words.js" as Words

MeterLine {
    id: root
    property var eng
    property var gpu                 // the engine's normalised entry
    property int total: 1
    property var temp: null          // this card's temperature, when a zone plainly is this card's
    readonly property bool hasLoad: !!gpu && gpu.loadPercent >= 0
    readonly property bool hasVram: !!gpu && gpu.vramPercent >= 0
    readonly property string vramText: gpu && gpu.vramTotalMb > 0 && gpu.vramUsedMb >= 0
        ? qsTr("%1 of %2 GB").arg(Words.gb(gpu.vramUsedMb)).arg(Words.gb(gpu.vramTotalMb)) : ""
    readonly property var loadHistory: gpu ? eng.history["gpu." + gpu.index + ".load"] || [] : []
    readonly property var vramHistory: gpu ? eng.history["gpu." + gpu.index + ".vram"] || [] : []
    objectName: "meter_gpu" + (gpu ? gpu.index : 0)
    title: total > 1 ? qsTr("Graphics card %1").arg(gpu.index + 1) : qsTr("Graphics card")
    // a phone card with one card to show says how full it is; the model's name is in the opened part
    readonly property bool short: card && total === 1 && vramText !== ""
    detail: !gpu ? "" : Words.join([short ? vramText : gpu.label, temp === null ? "" : Words.temperature(temp)])
    note: Words.join([short ? gpu.label : "", gpu && gpu.freqHz > 0 ? qsTr("%1 GHz").arg((gpu.freqHz / 1e9).toFixed(2)) : "",
                      hasLoad && hasVram ? qsTr("memory %1").arg(Words.percent(gpu.vramPercent)) : ""])
    message: hasLoad || hasVram ? "" : qsTr("Stats unavailable")
    value: hasLoad ? Words.percent(gpu.loadPercent) : hasVram ? Words.percent(gpu.vramPercent) : ""
    sub: short ? "" : vramText
    values: hasLoad ? loadHistory : vramHistory
    values2: hasLoad && hasVram ? vramHistory : []
    words: hasLoad && hasVram ? [qsTr("Load"), qsTr("Memory")] : []
    chartTitle: hasLoad ? qsTr("Graphics card load") : qsTr("Graphics memory")
    chartTitle2: hasLoad && hasVram ? qsTr("Graphics memory") : ""
}
