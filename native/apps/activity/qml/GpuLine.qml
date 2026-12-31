// SPDX-License-Identifier: AGPL-3.0-or-later
// One graphics card: load and graphics memory as the controller reports them for that card.
import QtQuick
import Taos.Apps 1.0
import "Words.js" as Words

MeterLine {
    id: root
    property var history: ({})
    property var gpu                 // the normalised entry of the engine or of another machine
    property int total: 1
    property var temp: null          // this card's temperature, when a zone plainly is this card's
    readonly property var gpuTemp: (root.gpu && root.gpu.temperature !== undefined && root.gpu.temperature !== null) ? root.gpu.temperature : null
    readonly property var gpuWatts: (root.gpu && root.gpu.watts !== undefined && root.gpu.watts !== null) ? root.gpu.watts : null
    readonly property bool hasLoad: !!gpu && gpu.loadPercent !== undefined && gpu.loadPercent !== null && gpu.loadPercent >= 0
    readonly property bool hasVram: !!gpu && gpu.vramPercent !== undefined && gpu.vramPercent !== null && gpu.vramPercent >= 0
    readonly property string vramText: gpu && gpu.vramTotalMb !== null && gpu.vramTotalMb !== undefined && gpu.vramTotalMb > 0 && gpu.vramUsedMb !== null && gpu.vramUsedMb !== undefined
        ? qsTr("%1 of %2 GB").arg(Words.gb(gpu.vramUsedMb)).arg(Words.gb(gpu.vramTotalMb)) : ""
    readonly property var loadHistory: gpu ? (root.history["gpu." + gpu.index + ".load"] || []) : []
    readonly property var vramHistory: gpu ? (root.history["gpu." + gpu.index + ".vram"] || []) : []
    baseObjectName: "meter_gpu" + (gpu ? (gpu.index !== undefined ? gpu.index : 0) : 0)
    title: total > 1 ? qsTr("Graphics card %1").arg((gpu && gpu.index !== undefined ? gpu.index : 0) + 1) : qsTr("Graphics card")
    // a phone card with one card to show says how full it is; the model's name is in the opened part
    readonly property bool short: card && total === 1 && vramText !== ""
    detail: !gpu ? "" : Words.join([short ? vramText : (gpu.label || gpu.model || gpu.type || ""), (root.gpuTemp !== null ? Words.temperature(root.gpuTemp) : (temp === null ? "" : Words.temperature(temp))),
                                     root.gpuWatts !== null ? qsTr("%1\u00a0W").arg(Number(root.gpuWatts).toFixed(0)) : ""])
    note: Words.join([short ? gpu.label || gpu.model || "" : "",
                      gpu && gpu.freqHz > 0 ? qsTr("%1 GHz").arg((gpu.freqHz / 1e9).toFixed(2)) : "",
                      gpu && gpu.freqMaxHz > 0 ? qsTr("max %1 GHz").arg((gpu.freqMaxHz / 1e9).toFixed(2)) : "",
                      hasLoad && hasVram ? qsTr("memory %1").arg(Words.percent(gpu.vramPercent)) : "",
                      gpu && gpu.sharedMemory ? qsTr("Shares system memory") : ""])
    message: (machine === "" && !hasLoad && !hasVram) ? qsTr("Stats unavailable") : ""
    value: hasLoad ? Words.percent(gpu.loadPercent) : (hasVram ? Words.percent(gpu.vramPercent) : "")
    sub: short ? "" : vramText
    values: hasLoad ? loadHistory : (hasVram ? vramHistory : [])
    values2: hasLoad && hasVram ? vramHistory : []
    words: hasLoad && hasVram ? [qsTr("Load"), qsTr("Memory")] : []
    chartTitle: hasLoad ? qsTr("Graphics card load") : qsTr("Graphics memory")
    chartTitle2: hasLoad && hasVram ? qsTr("Graphics memory") : ""
}
