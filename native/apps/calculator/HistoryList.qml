// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// What has been worked out since the app was opened, newest first. It is not saved. Press a line to use its
// result; right click, a long press or the Menu key offers the rest.
SideList {
    id: root
    property QtObject engine: null
    property bool closable: false
    readonly property int count: engine.history.length
    signal close()
    signal used()

    title: qsTr("History")
    searchable: false
    actionGlyph: closable ? "x" : ""
    actionName: qsTr("Close history")
    onAction: close()

    function use(index) {
        root.engine.useHistory(index)
        root.used()
    }

    EmptyState {
        objectName: "historyEmpty"
        visible: root.count === 0
        Layout.fillWidth: true
        Layout.topMargin: Look.space6
        glyph: "history"
        title: qsTr("No history yet")
        detail: qsTr("Results you work out appear here.")
    }
    Item { visible: root.count === 0; Layout.fillHeight: true }

    Rectangle {
        visible: root.count > 0
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.maximumHeight: rows.contentHeight
        Layout.minimumHeight: Math.min(rows.contentHeight, Look.minHit)
        radius: Look.radiusGroup
        color: Look.control
        ListView {
            id: rows
            objectName: "historyRows"
            anchors.fill: parent
            clip: true
            model: root.engine.history
            boundsBehavior: Flickable.StopAtBounds
            C.ScrollBar.vertical: TaosScrollBar {}
            delegate: C.AbstractButton {
                id: row
                required property var modelData
                required property int index
                objectName: "history_" + index
                width: rows.width
                implicitHeight: Math.max(Look.minHit + Look.space3, lines.implicitHeight + 2 * Look.space2)
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("%1 equals %2").arg(modelData.expression).arg(modelData.result)
                Accessible.onPressAction: clicked()
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onMenuPressed: openMenu(width / 2, height)
                onClicked: root.use(index)
                function openMenu(px, py) {
                    const at = row.mapToItem(root, px, py)
                    menu.row = index
                    menu.x = Math.max(0, Math.min(at.x, root.width - menu.width))
                    menu.y = Math.max(0, Math.min(at.y, root.height - menu.implicitHeight))
                    menu.open()
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: (point) => row.openMenu(point.position.x, point.position.y)
                }
                onPressAndHold: openMenu(pressX, pressY)
                background: Rectangle {
                    color: row.down ? Look.pressed : row.hovered ? Look.hover : "transparent"
                    radius: Look.radiusGroup
                    border.width: row.visualFocus ? 2 : 0
                    border.color: Look.focusRing
                    Rectangle {
                        visible: row.index > 0
                        x: Look.space4
                        width: parent.width - 2 * Look.space4
                        height: 1
                        color: Look.hairline
                    }
                }
                contentItem: Item {
                    implicitHeight: lines.implicitHeight
                    Column {
                        id: lines
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: Look.space4
                        anchors.rightMargin: Look.space4
                        TaosText {
                            width: parent.width
                            horizontalAlignment: Text.AlignRight
                            wrapMode: Text.WrapAnywhere
                            text: row.modelData.expression
                            color: Look.textSecondary
                            font.pixelSize: Look.line
                            Accessible.ignored: true
                        }
                        TaosText {
                            width: parent.width
                            horizontalAlignment: Text.AlignRight
                            wrapMode: Text.WrapAnywhere
                            text: row.modelData.result
                            font.pixelSize: Look.cardTitle
                            font.weight: Font.DemiBold
                            Accessible.ignored: true
                        }
                    }
                }
            }
        }
    }
    Item { visible: root.count > 0; Layout.fillHeight: true }
    PillButton {
        objectName: "clearHistory"
        visible: root.count > 0
        Layout.alignment: Qt.AlignHCenter
        big: true
        danger: true
        glyph: "trash"
        text: qsTr("Clear history")
        onClicked: root.engine.clearHistory()
    }

    MoveMenu {
        id: menu
        objectName: "historyMenu"
        property int row: -1
        parent: root
        options: [
            { id: "use", text: qsTr("Use result"), glyph: "undo", enabled: true, reason: "" },
            { id: "result", text: qsTr("Copy result"), glyph: "file", enabled: true, reason: "" },
            { id: "expression", text: qsTr("Copy calculation"), glyph: "file", enabled: true, reason: "" },
            { id: "remove", text: qsTr("Remove from history"), glyph: "trash", enabled: true, reason: "" }
        ]
        onChosen: (id) => {
            const entry = root.engine.history[row]
            if (id === "use")
                root.use(row)
            else if (id === "remove")
                root.engine.removeHistory(row)
            else if (entry)
                root.engine.copyText(entry[id])
        }
    }
}
