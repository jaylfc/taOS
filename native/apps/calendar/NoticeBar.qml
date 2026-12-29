// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// What just happened, with its way back.
Rectangle {
    id: root
    required property var engine
    property real maxWidth: 480
    readonly property var notice: engine.notice
    objectName: "cal.notice"
    visible: notice.text !== undefined
    width: Math.min(maxWidth, row.implicitWidth + 2 * Look.space4)
    height: Math.max(44, row.implicitHeight + 2 * Look.space2)
    radius: Math.min(22, height / 2)
    color: Look.raised
    border.width: 1
    border.color: notice.tone === "warning" ? Look.warning : Look.glassStroke
    Accessible.role: Accessible.AlertMessage
    Accessible.name: notice.text || ""

    RowLayout {
        id: row
        anchors { fill: parent; leftMargin: Look.space4; rightMargin: Look.space2 }
        spacing: Look.space2
        Glyph { visible: root.notice.tone === "warning"; name: "alert"; size: 16; color: Look.warning }
        TaosText {
            Layout.fillWidth: true
            Layout.maximumWidth: root.maxWidth - 140
            text: root.notice.text || ""
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
        }
        PillButton {
            objectName: "cal.notice.undo"
            visible: root.notice.undo === true && root.engine.canUndo
            Layout.preferredHeight: Look.isCompact(Window.width) ? 48 : 30
            glyph: "undo"
            text: qsTr("Undo")
            onClicked: root.engine.undo()
        }
        RoundButton {
            objectName: "cal.notice.close"
            size: Look.isCompact(Window.width) ? 48 : 28
            glyph: "x"
            accessibleName: qsTr("Dismiss")
            onClicked: root.engine.dismissNotice()
        }
    }
}
