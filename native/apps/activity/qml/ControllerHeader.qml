// SPDX-License-Identifier: AGPL-3.0-or-later
// The controller: its disc, what it is, and the two things that can be done to it.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import "Words.js" as Words

RowLayout {
    id: root
    property var eng
    property bool admin: false
    spacing: Look.space4

    readonly property string hardwareLine: {
        const cpu = eng.activity.cpu || ({}), hw = eng.hardware, mem = eng.activity.memory || ({})
        const cores = cpu.cores ? cpu.cores.length : 0
        const mb = hw.ram_mb > 0 ? hw.ram_mb : mem.total_mb || 0
        return Words.join([cores > 0 ? qsTr("%1 cores").arg(cores) : "",
                           mb > 0 ? qsTr("%1 GB memory").arg(Math.round(mb / 1024)) : ""])
    }

    Avatar { filled: true; glyph: "server"; agentColor: Look.fillHue("blue"); size: Look.discHead }
    Column {
        Layout.fillWidth: true
        spacing: Look.space1 / 2
        TaosText {
            width: parent.width
            text: root.eng.controllerLabel
            font.pixelSize: Look.pageTitle
            font.weight: Font.Bold
            elide: Text.ElideRight
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        TaosText {
            width: parent.width
            text: root.hardwareLine
            elide: Text.ElideRight
            color: Look.textSecondary
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }
    PillButton {
        objectName: "restartButton"
        visible: root.admin
        big: true
        glyph: "restart"
        text: qsTr("Restart AI services")
        onClicked: root.eng.askRestart()
    }
    RoundButton {
        objectName: "refreshButton"
        glyph: "refresh"
        accessibleName: qsTr("Refresh")
        onClicked: root.eng.refresh()
    }
}
