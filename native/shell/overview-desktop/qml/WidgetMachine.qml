// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop
import "Fmt.js" as Fmt

// This computer, read locally: processor, memory and every graphics card it has (none, one or a mix).
GlassCard {
    id: w
    widgetId: "machine"
    title: qsTr("This computer")
    summary: Board.summaries["machine"] || ""
    trailing: Local.hostname

    component Gauge: Column {
        id: g
        property string name
        property string figure
        property string note
        property real value: -1
        property bool levels: true
        width: parent.width
        spacing: Math.round(6 * w.s)
        Item {
            width: parent.width
            height: n.height
            Label { id: n; text: g.name; font.weight: Font.Medium; Accessible.ignored: true }
            Label {
                anchors.right: parent.right
                role: "data"
                text: g.figure
                Accessible.ignored: true
            }
        }
        // A clock speed is not a load: no bar for it, the figure and the note say what it is.
        Meter { visible: g.levels; width: g.width; value: g.value; label: g.name }
        Label { visible: g.note.length > 0; role: "caption"; width: g.width; text: g.note; Accessible.ignored: true }
        Accessible.role: Accessible.StaticText
        Accessible.name: name + ": " + figure + (note ? ", " + note : "")
    }

    Column {
        width: parent.width
        spacing: Math.round(14 * w.s)
        Gauge {
            name: qsTr("Processor")
            value: Local.cpuPercent
            figure: Fmt.pct(Local.cpuPercent)
            note: (Local.cores > 0 ? qsTr("%1 threads").arg(Local.cores) : "") + (Local.load1 >= 0 ? " · " + qsTr("load %1").arg(Local.load1.toFixed(2)) : "") + " · " + Fmt.uptime(Local.uptimeSecs)
        }
        Gauge {
            name: qsTr("Memory")
            value: Local.memTotalBytes > 0 ? 100 * Local.memUsedBytes / Local.memTotalBytes : -1
            figure: Local.memTotalBytes > 0 ? qsTr("%1 of %2").arg(Fmt.bytes(Local.memUsedBytes)).arg(Fmt.bytes(Local.memTotalBytes)) : qsTr("Not available")
        }
        Label {
            visible: Gpus.cards.length === 0
            role: "secondary"
            text: qsTr("No graphics card found")
        }
        Repeater {
            model: Gpus.cards
            Gauge {
                required property var modelData
                name: modelData.name
                levels: modelData.busy >= 0
                value: modelData.busy >= 0 ? modelData.busy : modelData.freqMhz >= 0 && modelData.freqMaxMhz > 0 ? 100 * modelData.freqMhz / modelData.freqMaxMhz : -1
                figure: modelData.busy >= 0 ? Fmt.pct(modelData.busy)
                      : modelData.freqMhz === 0 ? qsTr("Idle")
                      : modelData.freqMhz > 0 ? qsTr("%1 MHz").arg(Math.round(modelData.freqMhz)) : qsTr("Not available")
                note: {
                    var parts = []
                    if (modelData.vramTotal > 0) parts.push(qsTr("memory %1 of %2").arg(Fmt.bytes(modelData.vramUsed)).arg(Fmt.bytes(modelData.vramTotal)))
                    if (modelData.tempC >= 0) parts.push(qsTr("%1 °C").arg(Math.round(modelData.tempC)))
                    if (modelData.busy < 0 && modelData.freqMhz >= 0) parts.push(qsTr("clock speed shown, load not reported"))
                    if (modelData.display) parts.push(qsTr("drives the display"))
                    return parts.join(" · ")
                }
            }
        }
    }
}
