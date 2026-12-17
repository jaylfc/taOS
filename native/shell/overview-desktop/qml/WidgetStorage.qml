// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop
import "Fmt.js" as Fmt

// Disks, the container storage pools and the backup schedule.
GlassCard {
    id: w
    widgetId: "storage"
    title: qsTr("Storage and backup")
    summary: Board.summaries["storage"] || ""
    readonly property int maxDisks: 6
    Column {
        width: parent.width
        spacing: Math.round(10 * w.s)
        Repeater {
            model: Local.disks.slice(0, w.maxDisks)
            Column {
                required property var modelData
                readonly property string name: modelData.path === "/" ? qsTr("System") : modelData.path.split("/").pop()
                width: parent.width
                spacing: Math.round(5 * w.s)
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("%1 (%2): %3 of %4 used").arg(name).arg(modelData.path).arg(Fmt.bytes(modelData.used)).arg(Fmt.bytes(modelData.total))
                Item {
                    width: parent.width
                    height: dn.height
                    Label { id: dn; text: parent.parent.name; font.weight: Font.Medium; width: parent.width * 0.55; Accessible.ignored: true }
                    Label {
                        anchors.left: dn.left; anchors.leftMargin: dn.implicitWidth + Math.round(8 * w.s)
                        anchors.baseline: dn.baseline
                        width: parent.width * 0.55 - dn.implicitWidth - Math.round(8 * w.s)
                        role: "caption"
                        text: modelData.fs + (modelData.readOnly ? " · " + qsTr("read only") : "")
                        Accessible.ignored: true
                    }
                    Label {
                        anchors.right: parent.right
                        role: "data"
                        color: Style.textSecondary
                        text: qsTr("%1 of %2").arg(Fmt.bytes(modelData.used)).arg(Fmt.bytes(modelData.total))
                        Accessible.ignored: true
                    }
                }
                Meter { width: parent.width; value: modelData.percent; label: parent.name; Accessible.ignored: true }
            }
        }
        Rectangle { width: parent.width; height: 1; color: Style.hairline }
        Label { role: "caption"; text: qsTr("Container pools") }
        Label { visible: !Pools.available; role: "secondary"; text: qsTr("Not available on this computer") }
        Repeater {
            model: Pools.pools
            RowLine {
                required property var modelData
                dot: modelData.state === "Created" ? "ok" : "warning"
                text: modelData.name
                detail: modelData.driver + " · " + (modelData.usedBy === 1 ? qsTr("1 item") : qsTr("%1 items").arg(modelData.usedBy))
                value: modelData.state === "Created" ? qsTr("Ready") : modelData.state
            }
        }
        Rectangle { width: parent.width; height: 1; color: Style.hairline }
        RowLine {
            readonly property string freq: Feed.backup.frequency || ""
            dot: freq === "" ? "idle" : freq === "off" ? "warning" : "ok"
            text: freq === "" ? qsTr("Backup schedule not available") : freq === "off" ? qsTr("Automatic backup is off") : qsTr("Automatic backup: %1").arg(freq)
            detail: freq === "off" ? qsTr("Turn it on in Settings, Backup") : qsTr("Last backup result is not reported yet")
        }
    }
}
