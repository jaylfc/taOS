// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// "Add a section": the sections that are away, two to a row. A click (or Enter) puts one back where it was; dragging
// one onto the dock puts it where it is dropped. `host` is the screen: it knows where the dock is.
Column {
    id: list
    property Item host
    spacing: 8

    Text {
        text: qsTr("Add a section")
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: 13
        font.weight: Font.DemiBold
    }
    Text {
        objectName: "dock-add-empty"
        visible: Dock.editAvailable.length === 0
        width: parent.width
        wrapMode: Text.WordWrap
        text: qsTr("Every section is in the dock. Press minus on one to put it back here.")
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: 13
    }
    Grid {
        id: grid
        width: parent.width
        columns: width < 340 ? 1 : 2
        spacing: 8
        Repeater {
            model: Dock.editAvailable
            delegate: Rectangle {
                id: card
                required property var modelData
                objectName: "dock-add:" + modelData.id
                width: (grid.width - grid.spacing * (grid.columns - 1)) / grid.columns
                height: 54
                radius: 14
                color: m.containsMouse ? Theme.pressed : Theme.hover
                border.width: activeFocus ? 2 : 0
                border.color: Theme.focusRing
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Add %1 to the dock").arg(modelData.label)
                Accessible.description: modelData.hint
                Accessible.focusable: true
                Accessible.onPressAction: Dock.editAdd(modelData.id)
                Keys.onReturnPressed: Dock.editAdd(modelData.id)
                Keys.onEnterPressed: Dock.editAdd(modelData.id)
                Keys.onSpacePressed: Dock.editAdd(modelData.id)
                Rectangle {
                    x: 12; y: 10; width: 34; height: 34; radius: 17
                    color: Theme.hover
                    DockSectionGlyph { anchors.centerIn: parent; section: card.modelData.id }
                }
                Column {
                    x: 58; anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - x - 30
                    Text { width: parent.width; elide: Text.ElideRight; text: card.modelData.label; color: Theme.text; font.family: Theme.fontStack; font.pixelSize: 14; font.weight: Font.DemiBold }
                    Text { width: parent.width; elide: Text.ElideRight; text: card.modelData.hint; color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: 13 }
                }
                Text {
                    anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                    text: "+"; color: Theme.accent; font.family: Theme.fontStack; font.pixelSize: 20
                    Accessible.ignored: true
                }
                MouseArea {
                    id: m
                    anchors.fill: parent
                    hoverEnabled: true
                    preventStealing: true
                    property point from
                    property bool moved: false
                    function at(e) { return mapToItem(list.host, e.x, e.y) }
                    onPressed: (e) => { from = Qt.point(e.x, e.y); moved = false }
                    onPositionChanged: (e) => {
                        if (!pressed) return
                        if (!moved && Math.abs(e.x - from.x) + Math.abs(e.y - from.y) < 10) return
                        moved = true
                        list.host.dragNew(card.modelData, at(e))
                    }
                    onReleased: (e) => { if (moved) list.host.dropNew(at(e)); else Dock.editAdd(card.modelData.id) }
                    onCanceled: list.host.cancelNew()
                }
            }
        }
    }
}
