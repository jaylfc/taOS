// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// A value to hand on: a caption, the value (selectable, never editable) and a Copy button that says "Copied"
// for a moment. `big` shows a short code (a PIN) large and spaced; `wrap` lets a long sentence wrap.
// `masked` hides the value behind 12 dots, whatever its length; the real value is still copied. While `masked`,
// a Show / Hide button reveals it for as long as the person wants. `showName` is the button's objectName.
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
    property string showName: ""
    /// The person pressed Show on a masked value.
    property bool revealed: false
    readonly property bool hidden: root.masked && !root.revealed
    onValueChanged: revealed = false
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
                text: root.hidden ? root.maskChar.repeat(12) : root.value
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: root.wrap ? TextEdit.Wrap : TextEdit.NoWrap
                clip: !root.wrap
                // The value is 17 px tall: on a phone a tap near it, inside the field, still lands on it.
                TouchTarget {}
                color: Look.text
                selectionColor: Look.selection
                selectedTextColor: Look.text
                font.family: root.big || root.mono ? Look.monoFamily : Look.family
                font.pixelSize: root.big ? Look.display : Look.body
                font.weight: root.big ? Font.DemiBold : Font.Normal
                font.letterSpacing: root.big ? 6 : 0
                Accessible.role: Accessible.StaticText
                Accessible.name: root.hidden ? root.label + qsTr(" (hidden)") : root.label + ": " + root.value
            }
            TaosButton {
                id: showBtn
                objectName: root.showName
                visible: root.masked
                Layout.alignment: Qt.AlignVCenter
                text: root.revealed ? qsTr("Hide") : qsTr("Show")
                variant: "ghost"
                compact: true
                accessibleName: root.revealed ? qsTr("Hide") : qsTr("Show")
                onClicked: root.revealed = !root.revealed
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
