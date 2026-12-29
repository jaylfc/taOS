// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Style 1.0

// A search box, fully round: 38 px, 44 on a phone. Escape or the cross empties it; `escaped` says Escape was pressed,
// for an owner that also leaves the box then.
C.TextField {
    id: root
    property string accessibleName: qsTr("Search")
    signal escaped()

    TouchTarget {}
    implicitWidth: 240
    implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 38
    placeholderText: qsTr("Search")
    font.family: Look.family
    font.pixelSize: Look.body
    color: Look.text
    placeholderTextColor: Look.textTertiary
    selectionColor: Look.selection
    selectedTextColor: Look.text
    leftPadding: 38
    rightPadding: clear.visible ? 38 : 14
    topPadding: 0; bottomPadding: 0
    verticalAlignment: TextInput.AlignVCenter
    Accessible.name: accessibleName
    Accessible.role: Accessible.EditableText
    Keys.onEscapePressed: (e) => { if (text !== "") text = ""; else e.accepted = false; escaped() }
    background: Rectangle {
        radius: height / 2
        color: Look.control
        border.width: root.activeFocus ? 2 : 0
        border.color: Look.focusRing
    }
    Glyph {
        x: 13
        anchors.verticalCenter: parent.verticalCenter
        name: "search"
        size: 15
        stroke: 2
        color: Look.textTertiary
    }
    C.AbstractButton {
        id: clear
        objectName: "searchClear"
        visible: root.text !== ""
        anchors.right: parent.right
        anchors.rightMargin: 5
        anchors.verticalCenter: parent.verticalCenter
        width: 28; height: 28
        TouchTarget {}
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Clear search")
        Accessible.onPressAction: clicked()
        Keys.onReturnPressed: clicked()
        onClicked: { root.text = ""; root.forceActiveFocus() }
        background: Rectangle {
            radius: height / 2
            color: clear.down ? Look.pressed : clear.hovered ? Look.hover : "transparent"
            border.width: clear.visualFocus ? 2 : 0
            border.color: Look.focusRing
        }
        contentItem: Glyph { name: "x"; size: 14; stroke: 2.2; color: Look.textSecondary }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
}
