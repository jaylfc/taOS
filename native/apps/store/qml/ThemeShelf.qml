// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// Discover's themes: the installed ones as cards of their own colours. A press goes to the Themes section.
Column {
    id: root
    property var themes: []
    signal chosen()
    spacing: Look.space3

    StableModel { id: stable; source: root.themes.slice(0, 4) }

    SectionHeader { width: root.width; title: qsTr("Themes"); strong: true; onAction: root.chosen() }
    Grid {
        id: grid
        columns: Math.max(1, Math.min(4, Math.floor((root.width + Look.space4) / (Look.storeThemeMin + Look.space4))))
        columnSpacing: Look.space4; rowSpacing: Look.space4
        Repeater {
            model: stable.value
            delegate: C.ItemDelegate {
                id: tc
                required property var modelData
                width: Math.floor((root.width - (grid.columns - 1) * grid.columnSpacing) / grid.columns)
                height: Look.storeThemeCard
                padding: 0; topPadding: 0; bottomPadding: 0
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                objectName: "disc-theme-" + modelData.id
                Accessible.role: Accessible.Button
                Accessible.name: modelData.name + (modelData.current ? ", " + qsTr("in use") : "")
                Accessible.description: modelData.description
                onClicked: root.chosen()
                Keys.onReturnPressed: root.chosen()
                background: Rectangle {
                    radius: Look.storeCoverRadius
                    color: Look.surface
                    border.width: tc.visualFocus ? 2 : 0
                    border.color: Look.focusRing
                    Rectangle { anchors.fill: parent; radius: parent.radius; color: tc.hovered ? Look.hover : "transparent" }
                }
                contentItem: Item {
                    // the theme's own colours (its data, not this window's tokens)
                    Rectangle {
                        id: swatch
                        x: Look.space3; y: Look.space3
                        width: parent.width - 2 * x
                        height: parent.height - name.height - 3 * Look.space3
                        radius: Look.radius10
                        color: tc.modelData.swatches[0]
                        border.width: 1; border.color: Look.hairline
                        Rectangle { x: 10; y: 10; width: parent.width * 0.42; height: parent.height - 20; radius: 6; color: tc.modelData.swatches[1] }
                        Rectangle { x: parent.width * 0.42 + 22; y: 16; width: parent.width * 0.3; height: 8; radius: 4; color: tc.modelData.swatches[2] }
                        Rectangle { x: parent.width * 0.42 + 22; y: 32; width: parent.width * 0.2; height: 6; radius: 3; color: tc.modelData.swatches[1] }
                    }
                    Item {
                        id: name
                        x: Look.space3; y: swatch.y + swatch.height + Look.space3
                        width: parent.width - 2 * x
                        height: Look.space5
                        TaosText { anchors.left: parent.left; anchors.right: inUse.left; anchors.rightMargin: Look.space2
                                   anchors.verticalCenter: parent.verticalCenter; text: tc.modelData.name; elide: Text.ElideRight
                                   font.pixelSize: Look.title; font.weight: Font.DemiBold }
                        Chip { id: inUse; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                               visible: tc.modelData.current; width: visible ? implicitWidth : 0; text: qsTr("In use"); tone: "success"; glyph: "check" }
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
