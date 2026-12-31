// SPDX-License-Identifier: AGPL-3.0-or-later
// One other machine: its name, what it is, how old its figures are, and the figures, which can be folded away.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0
import "ModelWords.js" as ModelWords
import "Words.js" as Words

Panel {
    id: section
    property var device
    property var eng
    property bool admin: false
    readonly property string key: device ? device.id || device.name || "" : ""
    readonly property string machineName: device ? device.name || key : ""
    readonly property var hw: device && device.hardware ? device.hardware : ({})
    readonly property var stats: device && device.stats ? device.stats : null
    readonly property bool online: !!device && device.online === true
    readonly property real age: device ? device.age_seconds || 0 : 0
    readonly property bool folded: eng.foldedRevision >= 0 && eng.isFolded(key)
    objectName: "deviceSection_" + key

    function machineLine() {
        const cpu = hw.cpu || ({})
        const name = (cpu.model || "").replace(/\((R|TM)\)/gi, "").replace(/\s+(CPU\s+)?@.*$/i, "").replace(/\s+/g, " ").trim()
        const mb = hw.ram_mb > 0 ? hw.ram_mb : stats && stats.memory ? stats.memory.total_mb || 0 : 0
        const old = !online || age > 30    // a machine that reports is never this late
        return Words.join([name, cpu.cores > 0 ? qsTr("%1 cores").arg(cpu.cores) : "",
                           mb > 0 ? qsTr("%1 GB memory").arg(Math.round(mb / 1024)) : "",
                           old && stats ? qsTr("figures from %1 ago").arg(ModelWords.ago(age))
                           : !online ? qsTr("last seen %1 ago").arg(ModelWords.ago(age)) : ""])
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        Avatar { filled: true; glyph: "server"; size: Look.discRow; agentColor: Look.fillHue("teal"); offline: !section.online }
        Column {
            Layout.fillWidth: true
            TaosText {
                width: parent.width
                text: section.machineName
                font.pixelSize: Look.title
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            TaosText {
                objectName: "machineLine"
                width: parent.width
                visible: text !== ""
                text: section.machineLine()
                font.pixelSize: Look.line
                color: Look.textSecondary
                wrapMode: Text.Wrap
            }
        }
        Chip { visible: !section.online; text: qsTr("Offline"); tone: "warning"; accessibleName: qsTr("Status: Offline") }
        RoundButton {
            objectName: "foldButton_" + section.key
            visible: section.stats !== null
            glyph: section.folded ? "chevron-down" : "chevron-up"
            accessibleName: section.folded ? qsTr("Show the figures of %1").arg(section.machineName)
                                           : qsTr("Hide the figures of %1").arg(section.machineName)
            onClicked: section.eng.setFolded(section.key, !section.folded)
        }
    }
    TaosText {
        objectName: "noFigures"
        Layout.fillWidth: true
        visible: section.stats === null && section.admin
        text: section.online ? qsTr("This machine does not send figures yet. Update it to see them.") : qsTr("No figures yet.")
        font.pixelSize: Look.line
        color: Look.textSecondary
        wrapMode: Text.Wrap
    }
    Meters {
        visible: section.stats !== null && !section.folded
        Layout.fillWidth: true
        machine: section.machineName
        meterData: Devices.convert(section.device || ({}))
    }
}
