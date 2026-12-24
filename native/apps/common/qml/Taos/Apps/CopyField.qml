// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A value to hand on: a caption, the value (selectable, never editable) and a Copy button that says "Copied"
// for a moment. `big` shows a short code (a PIN) large and spaced; `wrap` lets a long sentence wrap.
// `masked` hides the value (shows ••••) until the user clicks Copy; the real value is still copied.
ColumnLayout {
    id: root
    property string label: ""
    property string value: ""
    property bool big: false
    property bool mono: false
    property bool wrap: false
    property bool masked: false
    property string maskChar: "•"
    property string valueName: ""
    property string copyName: ""
    property string copyAccessibleName: qsTr("Copy %1").arg(label)
    spacing: Look.space1 + 2

    TaosText { text: root.label; font.pixelSize: Look.small; font.weight: Font.Medium; color: Look.textSecondary }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: Math.max(root.big ? 64 : 40, valueText.implicitHeight + Look.space2 * 2)
        radius: Look.radiusControl
        color: Look.field
        border.width: 1
        border.color: Look.hairline
        RowLayout {
            anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space2 - 2 }
            spacing: Look.space2
            TextEdit {
                id: valueText
                objectName: root.valueName
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                text: root.masked ? root.maskChar.repeat(Math.min(root.value.length, 24)) : root.value
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: root.wrap ? TextEdit.Wrap : TextEdit.NoWrap
                clip: !root.wrap
                color: Look.text
                selectionColor: Look.selection
                selectedTextColor: Look.text
                font.family: root.big || root.mono ? Look.monoFamily : Look.family
                font.pixelSize: root.big ? Look.display : Look.body
                font.weight: root.big ? Font.DemiBold : Font.Normal
                font.letterSpacing: root.big ? 6 : 0
                Accessible.role: Accessible.StaticText
                Accessible.name: root.label + (root.masked ? qsTr(" (hidden)") : ": " + root.value)
            }
            TaosButton {
                id: copyBtn
                objectName: root.copyName
                property bool done: false
                Layout.alignment: Qt.AlignVCenter
                text: done ? qsTr("Copied") : qsTr("Copy")
                glyph: done ? "check" : ""
                variant: done ? "success" : "default"
                compact: true
                accessibleName: done ? qsTr("Copied") : root.copyAccessibleName
                onClicked: {
                    valueText.selectAll()
                    valueText.copy()
                    valueText.deselect()
                    done = true
                    copiedTimer.restart()
                }
                Timer { id: copiedTimer; interval: 1600; onTriggered: copyBtn.done = false }
            }
        }
    }
}
