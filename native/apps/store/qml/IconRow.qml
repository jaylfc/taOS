// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// Web apps as large icons with their names, spread along the width; what does not fit goes on a next line. A press
// opens the app's page, where Get is. Arrow keys move between them.
Item {
    id: root
    property var items: []
    property string tag: "disc"
    signal openDetail(string id)
    readonly property real overhang: Look.space4            // a cell is wider than its icon: the row reaches past the column
    readonly property real span: width + 2 * overhang
    readonly property int columns: Math.max(1, Math.min(items.length, Math.floor(span / Look.storeWebCell)))
    readonly property real gap: columns < 2 ? 0 : Math.min(Look.storeWebGapMax,
                                                          Math.floor((span - columns * Look.storeWebCell) / (columns - 1)))
    implicitHeight: grid.height
    height: implicitHeight

    function focusCell(i) { const c = rep.itemAt(i); if (c) c.forceActiveFocus(Qt.TabFocusReason) }

    StableModel { id: stable; source: root.items }

    Grid {
        id: grid
        x: -root.overhang
        columns: root.columns
        columnSpacing: root.gap; rowSpacing: Look.space3
        Repeater {
            id: rep
            model: stable.value
            delegate: C.ItemDelegate {
                id: cell
                required property var modelData
                required property int index
                readonly property string name: modelData.name
                width: Look.storeWebCell
                padding: 0
                topPadding: Look.space1; bottomPadding: Look.space1
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                objectName: root.tag + "-" + modelData.id
                Accessible.role: Accessible.Button
                Accessible.name: name
                Accessible.onPressAction: clicked()
                onClicked: root.openDetail(modelData.id)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onRightPressed: root.focusCell(index + 1)
                Keys.onLeftPressed: root.focusCell(index - 1)
                Keys.onDownPressed: root.focusCell(index + root.columns)
                Keys.onUpPressed: root.focusCell(index - root.columns)
                scale: down ? 0.96 : 1
                Behavior on scale { NumberAnimation { duration: Look.fast; easing.type: Look.ease } }
                background: Rectangle {
                    radius: Look.radiusRow
                    color: cell.hovered ? Look.hover : "transparent"
                    border.width: cell.visualFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                contentItem: Column {
                    spacing: Look.space2
                    AppTile {
                        anchors.horizontalCenter: parent.horizontalCenter
                        size: Look.storeWebIcon
                        plate: true
                        name: cell.name
                        letter: cell.modelData.letter ? cell.modelData.letter : ""
                        iconUrl: cell.modelData.iconUrl ? cell.modelData.iconUrl : ""
                    }
                    TaosText {
                        // a name may reach a little into the gap beside its icon, so fewer are cut short
                        width: parent.width + Math.max(0, Math.min(root.gap - Look.space1, Look.space2))
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: cell.name
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignHCenter
                        font.pixelSize: Look.small
                        font.weight: Font.DemiBold
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
