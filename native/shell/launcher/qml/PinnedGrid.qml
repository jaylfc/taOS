// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The pinned apps as a grid of tiles. Columns follow the width; the menu's cursor is told how many there are.
Item {
    id: pg
    property real cellW: Style.space(88)
    property real cellH: Style.space(88)
    property bool showGroup: false
    property bool labelHangs: false
    readonly property int columns: Math.max(1, Math.floor(width / cellW))
    onColumnsChanged: Launcher.menu.setColumns("pinned", columns)
    Component.onCompleted: Launcher.menu.setColumns("pinned", columns)
    function ensureVisible() { if (Launcher.menu.zone === "pinned") grid.positionViewAtIndex(Launcher.menu.index, GridView.Contain) }
    Connections { target: Launcher.menu; function onCursorChanged() { pg.ensureVisible() } }

    GridView {
        id: grid
        anchors.fill: parent
        cellWidth: pg.width / pg.columns
        cellHeight: pg.cellH
        clip: true
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        model: Launcher.menu.pinned
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Pinned apps")
        delegate: AppTile {
            required property var model
            readonly property int index: model.index
            appId: model.appId; name: model.name; icon: model.icon; hasIcon: model.hasIcon; group: model.group
            locationLabel: model.locationLabel; locationKind: model.locationKind
            width: grid.cellWidth
            height: grid.cellHeight
            selected: Launcher.menu.zone === "pinned" && Launcher.menu.index === index
            showGroup: pg.showGroup
            labelRoom: Launcher.menu.pinned.labelled
            labelHangs: pg.labelHangs
            iconSize: Style.space(40)
            onActivated: Launcher.menu.activate("pinned", index)
            onContextRequested: Launcher.menu.openContextFor("pinned", index)
            onHovered: Launcher.menu.hover("pinned", index)
        }
    }
    Text {
        anchors.centerIn: parent
        visible: Launcher.menu.pinnedCount === 0
        width: parent.width - Style.space(24)
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: Launcher.menu.touch ? qsTr("Press and hold an app to add it to the home screen") : qsTr("Nothing is pinned yet. Right click an app and choose Pin to menu.")
        color: Style.textSecondary
        font.family: Style.fontStack
        font.pixelSize: Style.fontSize
    }
}
