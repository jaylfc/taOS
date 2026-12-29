// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The right-hand detail pane of a list or board: a header (a small line above the title, the title, actions),
// a close button, and a scrolling body. It sits beside the content, not over it, so what it shows stays live
// next to what it belongs to. On a phone the same item fills the screen and the close button becomes a back arrow.
Item {
    id: root
    property string eyebrow: ""
    property string title: ""
    property bool fullScreen: false
    property alias headerActions: actions.data
    default property alias content: body.data
    property alias flick: scroll
    signal closeRequested()
    Accessible.role: Accessible.Pane
    Accessible.name: title

    Rectangle { anchors.fill: parent; color: Look.surface }
    // full screen it lies over the page: nothing under it may take a press
    MouseArea { anchors.fill: parent; visible: root.fullScreen; acceptedButtons: Qt.AllButtons; onWheel: (wheel) => wheel.accepted = true }
    Rectangle { visible: !root.fullScreen; anchors.left: parent.left; width: 1; height: parent.height; color: Look.hairline }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 12
            Layout.bottomMargin: 8
            spacing: 8
            C.AbstractButton {
                id: closeBtn
                TouchTarget {}
                objectName: "inspectorClose"
                implicitWidth: root.fullScreen ? 44 : 28; implicitHeight: root.fullScreen ? 44 : 28
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.Button
                Accessible.name: root.fullScreen ? qsTr("Back") : qsTr("Close details")
                onClicked: root.closeRequested()
                background: Rectangle { radius: 8; color: closeBtn.hovered ? Look.hover : "transparent"
                                        border.width: closeBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                contentItem: Glyph { anchors.centerIn: parent; name: root.fullScreen ? "arrow-left" : "x"; size: 16; stroke: 2; color: Look.textSecondary }
            }
            TaosText {
                Layout.fillWidth: true
                text: root.eyebrow
                color: Look.textTertiary
                font.pixelSize: Look.small
                font.family: Look.monoFamily
                elide: Text.ElideRight
            }
            RowLayout { id: actions; spacing: 6 }
        }
        C.ScrollView {
            id: scroll
            C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
            C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                id: body
                width: scroll.availableWidth
                spacing: 14
            }
        }
    }
}
