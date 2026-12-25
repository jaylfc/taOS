// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One entry of a list: a done box and the text, struck through and marked "Done" when ticked off.
// Space ticks, Delete asks to remove it.
C.ItemDelegate {
    id: root
    required property var entry
    property bool narrow: false
    readonly property string entryText: entry.text !== undefined ? entry.text : ""
    readonly property bool done: entry.done === true
    readonly property bool pending: entry.pending === true
    signal tickRequested(bool done)
    signal removeAsked()
    /// The keyboard reached this row.
    signal focusTaken()
    onActiveFocusChanged: if (activeFocus) focusTaken()

    objectName: "entryRow-" + entry.id
    width: ListView.view ? ListView.view.width : implicitWidth
    height: Math.max(root.narrow ? Look.minHit : 40, textLine.implicitHeight + 2 * Look.space2)
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.ListItem
    Accessible.name: root.entryText + (root.done ? qsTr(", done") : qsTr(", open"))
    Keys.onSpacePressed: if (!root.pending) root.tickRequested(!root.done)
    Keys.onDeletePressed: if (!root.pending) root.removeAsked()

    background: Rectangle {
        radius: Look.radiusControl
        color: root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Look.hairline }
    }
    contentItem: RowLayout {
        spacing: Look.space2
        Item {
            Layout.leftMargin: Look.space1
            Layout.preferredWidth: root.narrow ? Look.minHit : 32
            Layout.preferredHeight: root.narrow ? Look.minHit : 32
            Rectangle {
                anchors.centerIn: parent
                width: 18; height: 18; radius: 5
                color: root.done ? Look.accent : Look.field
                border.width: 1
                border.color: root.done ? Look.accent : Look.textTertiary
                Glyph { anchors.centerIn: parent; name: "check"; size: 12; stroke: 2.6; color: Look.accentText; visible: root.done }
            }
            // the box a press ticks: it is also what a screen reader and the tests find
            MouseArea {
                objectName: "entryDone-" + root.entry.id
                anchors.fill: parent
                enabled: !root.pending
                cursorShape: Qt.PointingHandCursor
                onClicked: root.tickRequested(!root.done)
                readonly property bool checked: root.done
                Accessible.role: Accessible.CheckBox
                Accessible.name: qsTr("Done: %1").arg(root.entryText)
                Accessible.checked: root.done
                Accessible.checkable: true
                Accessible.onToggleAction: if (!root.pending) root.tickRequested(!root.done)
            }
        }
        TaosText {
            id: textLine
            Layout.fillWidth: true
            text: root.entryText
            font.pixelSize: Look.body
            font.strikeout: root.done
            color: root.done || root.pending ? Look.textTertiary : Look.text
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
        }
        TaosText {
            visible: root.done || root.pending
            text: root.pending ? qsTr("Adding...") : qsTr("Done")
            font.pixelSize: Look.small
            color: Look.textSecondary
        }
        TaosButton {
            objectName: "removeEntry-" + root.entry.id
            visible: !root.pending
            variant: "ghost"
            glyph: "trash"
            compact: !root.narrow
            accessibleName: qsTr("Remove %1").arg(root.entryText)
            Layout.rightMargin: Look.space1
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            Layout.minimumWidth: root.narrow ? Look.minHit : 0
            onClicked: root.removeAsked()
        }
    }
}
