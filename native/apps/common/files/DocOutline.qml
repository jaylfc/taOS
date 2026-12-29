// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The headings of the open document. The one being read is marked; click or Return goes to one.
ListView {
    id: root
    property var headings: []
    property int current: -1
    property int rowHeight: 30
    signal picked(int index)
    model: headings
    clip: true
    activeFocusOnTab: true
    boundsBehavior: Flickable.StopAtBounds
    currentIndex: -1
    keyNavigationEnabled: false
    Accessible.role: Accessible.List
    Accessible.name: qsTr("On this page")
    C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
    onActiveFocusChanged: if (activeFocus) currentIndex = Math.max(0, current)
    onCurrentChanged: if (!activeFocus && current >= 0) positionViewAtIndex(current, ListView.Contain)
    Keys.onUpPressed: currentIndex = Math.max(0, currentIndex - 1)
    Keys.onDownPressed: currentIndex = Math.min(count - 1, currentIndex + 1)
    Keys.onReturnPressed: if (currentIndex >= 0) picked(currentIndex)
    Keys.onEnterPressed: if (currentIndex >= 0) picked(currentIndex)
    delegate: C.AbstractButton {
        id: row
        required property var modelData
        required property int index
        readonly property bool on: root.current === index
        objectName: "outline-" + index
        width: root.width
        height: root.rowHeight
        focusPolicy: Qt.NoFocus
        hoverEnabled: true
        Accessible.role: Accessible.Link
        Accessible.name: on ? qsTr("%1, being read").arg(modelData.text) : modelData.text
        Accessible.onPressAction: clicked()
        onClicked: root.picked(index)
        background: Rectangle {
            radius: Look.radiusControl
            color: row.on ? Look.selection : row.down ? Look.pressed : row.hovered ? Look.hover : "transparent"
            border.width: root.activeFocus && root.currentIndex === row.index ? 2 : 0
            border.color: Look.focusRing
        }
        contentItem: TaosText {
            leftPadding: Look.space2 + (Math.max(1, row.modelData.level) - 1) * Look.space3
            rightPadding: Look.space2
            text: row.modelData.text
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            font.pixelSize: Look.body
            font.weight: row.on ? Font.DemiBold : Font.Normal
            color: row.on ? Look.text : Look.textSecondary
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
}
