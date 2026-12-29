// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The calculation and its result, at the foot of the space above the keys. A long one wraps and is never
// cut short: what does not fit is scrolled to. Right click, a long press or the Menu key copies and pastes.
Item {
    id: root
    objectName: "display"
    property QtObject engine: null
    readonly property bool done: engine.done
    activeFocusOnTab: true
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Display")
    Accessible.onPressAction: openMenu(width, height)

    function openMenu(px, py) {
        menu.x = Math.max(0, Math.min(px, width - menu.width))
        menu.y = Math.max(0, Math.min(py, height))
        menu.open()
    }
    function sizeFor(text, big) {
        if (text.length > 80)
            return Look.body
        if (!big || text.length > 20)
            return Look.heading
        return text.length <= 12 ? Look.display + Look.space4 : Look.display
    }
    Keys.onMenuPressed: openMenu(width, height)

    Rectangle {
        anchors.fill: parent
        radius: Look.radiusGroup
        color: "transparent"
        border.width: 2
        border.color: Look.focusRing
        visible: root.activeFocus
    }
    Flickable {
        id: scroll
        anchors.fill: parent
        anchors.margins: Look.space2
        clip: true
        contentWidth: width
        contentHeight: Math.max(height, words.height)
        boundsBehavior: Flickable.StopAtBounds
        onContentHeightChanged: contentY = contentHeight - height
        onHeightChanged: contentY = contentHeight - height

        Column {
            id: words
            width: scroll.width
            y: scroll.contentHeight - height
            spacing: Look.space1
            TaosText {
                objectName: "expressionText"
                width: parent.width
                horizontalAlignment: Text.AlignRight
                wrapMode: Text.WrapAnywhere
                text: root.engine.expression
                font.pixelSize: root.sizeFor(text, !root.done)
                font.weight: root.done ? Font.Normal : Font.DemiBold
                color: root.done ? Look.textSecondary : Look.text
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("Calculation: %1").arg(text)
            }
            TaosText {
                objectName: "resultText"
                width: parent.width
                visible: root.done
                horizontalAlignment: Text.AlignRight
                wrapMode: root.engine.failed ? Text.Wrap : Text.WrapAnywhere
                text: root.engine.result
                font.pixelSize: root.engine.failed ? Look.heading : root.sizeFor(text, true)
                font.weight: Font.DemiBold
                color: root.engine.failed ? Look.danger : Look.text
                Accessible.ignored: !visible
                Accessible.role: Accessible.StaticText
                Accessible.name: root.engine.failed ? qsTr("Error: %1").arg(text) : qsTr("Result: %1").arg(text)
            }
        }
    }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (point) => root.openMenu(point.position.x, point.position.y)
    }
    TapHandler {
        acceptedButtons: Qt.LeftButton
        onLongPressed: root.openMenu(point.position.x, point.position.y)
    }
    MoveMenu {
        id: menu
        objectName: "displayMenu"
        options: [
            { id: "copy", text: qsTr("Copy"), glyph: "file", enabled: true, reason: "" },
            { id: "paste", text: qsTr("Paste"), glyph: "download", enabled: true, reason: "" }
        ]
        onChosen: (id) => id === "copy" ? root.engine.copy() : root.engine.pasteClipboard()
    }
}
