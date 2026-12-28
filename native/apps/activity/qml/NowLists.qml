// SPDX-License-Identifier: AGPL-3.0-or-later
// "In memory now" and "Working on", each gone when it has nothing to show.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0
import "ModelWords.js" as ModelWords

GridLayout {
    id: root
    property var eng
    property var feed
    readonly property var models: eng.loadedModels
    readonly property var running: eng.tasks.filter(function (t) { return t.status === "running" })
    columns: width >= 560 ? 2 : 1
    columnSpacing: Look.space6 + Look.space4
    rowSpacing: Look.space4

    function sizeOf(m) {
        const mb = (m.ram_mb || 0) + (m.vram_mb || 0) || m.size_mb || 0
        return mb > 0 ? Fmt.mb(mb) : ""
    }
    function elapsed(t) {
        const s = t.started_at > 0 ? eng.now - t.started_at : t.elapsed_seconds
        if (s === undefined || s === null || s < 0) return ""
        return s < 60 ? qsTr("%1 s").arg(Math.round(s)) : s < 3600 ? qsTr("%1 min").arg(Math.floor(s / 60)) : qsTr("%1 h").arg(Math.floor(s / 3600))
    }
    component Heading: TaosText {
        font.pixelSize: Look.title; font.weight: Font.DemiBold
        Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
    }

    ColumnLayout {
        objectName: "inMemory"
        visible: root.models.length > 0
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.alignment: Qt.AlignTop
        spacing: 0
        Heading { text: qsTr("In memory now") }
        Repeater {
            model: root.models
            WorkRow {
                required property var modelData
                name: modelData.name
                line: ModelWords.doing(modelData, root.feed.states, root.eng.now)
                figure: root.sizeOf(modelData)
            }
        }
    }
    ColumnLayout {
        objectName: "workingOn"
        visible: root.running.length > 0
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.alignment: Qt.AlignTop
        spacing: 0
        Heading { text: qsTr("Working on") }
        Repeater {
            model: root.running
            WorkRow {
                required property var modelData
                readonly property var job: ModelWords.job(modelData.capability)
                glyph: job.glyph; hue: job.hue
                name: job.text
                line: [modelData.submitter ? qsTr("for %1").arg(modelData.submitter) : "",
                       modelData.resource ? qsTr("on %1").arg(modelData.resource) : ""].filter(function (s) { return s !== "" }).join(" ")
                figure: root.elapsed(modelData)
            }
        }
    }
}
